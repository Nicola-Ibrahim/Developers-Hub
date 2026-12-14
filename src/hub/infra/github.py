"""GitHub REST API adapter for connector-bound source and delivery operations."""

import asyncio
import base64
import json
import re
import stat
import time
import zlib
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Literal, cast
from urllib.parse import quote, urljoin, urlsplit
from uuid import UUID
from zipfile import BadZipFile, ZipFile

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from nacl.public import PublicKey, SealedBox

from hub.application.interfaces.delivery import (
    GitHubBranch,
    GitHubCommit,
    GitHubDeployment,
    GitHubDeploymentReference,
    GitHubExternalDeploymentReference,
    GitHubPullRequest,
    GitHubPullRequestReviewStatus,
    GitHubSourceArchive,
    GitHubWorkflow,
    GitHubWorkflowRun,
)
from hub.application.interfaces.integrations import (
    MAX_SOURCE_ARCHIVE_BYTES,
    MAX_SOURCE_IMPORT_CONTENT_BYTES,
    GitHubDeploymentEnvironment,
    GitHubProvider,
    GitHubRepository,
    ProviderCredential,
    SourceArchiveContent,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.delivery.source_revision import SourceRevision

_REPOSITORY_PATH = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")
_DEVELOPERS_HUB_BUILD_TITLE = re.compile(
    r"Developers-Hub build ([0-9a-fA-F-]{36}) ([0-9a-fA-F-]{36})\Z"
)
_MAX_ARCHIVE_FILES = 20_000
_DEVELOPERS_HUB_DEPLOYMENT_TITLE = re.compile(
    r"Developers-Hub deploy ([0-9a-fA-F-]{36}) ([0-9a-fA-F-]{36})\Z"
)
_MAX_ARCHIVE_FILE_BYTES = 100_000_000
_MAX_ARCHIVE_EXPANDED_BYTES = 500_000_000
_MAX_GITHUB_LIST_PAGES = 100


class GitHubProviderAdapter(GitHubProvider):
    def __init__(
        self,
        api_url: str = "https://api.github.com",
        *,
        app_id: str | None = None,
        app_private_key: str | None = None,
    ) -> None:
        if (app_id is None) != (app_private_key is None):
            raise ValueError("GitHub App ID and private key must be configured together.")
        if app_id is not None and not re.fullmatch(r"[0-9]{1,20}", app_id):
            raise ValueError("GitHub App ID is invalid.")
        self.api_url = api_url.rstrip("/")
        self._app_id = app_id
        self._private_key: rsa.RSAPrivateKey | None = None
        if app_private_key is not None:
            try:
                private_key = serialization.load_pem_private_key(
                    app_private_key.encode("utf-8"), password=None
                )
            except (TypeError, ValueError) as error:
                raise ValueError("GitHub App private key is invalid.") from error
            if not isinstance(private_key, rsa.RSAPrivateKey):
                raise ValueError("GitHub App private key must use RSA.")
            self._private_key = private_key
        self._installation_tokens: dict[int, tuple[str, datetime]] = {}
        self._installation_token_lock = asyncio.Lock()

    async def account(self, credential: ProviderCredential) -> str:
        if credential.access_token is None:
            raise HubApplicationError(
                "connector_credential_invalid", "GitHub credential is invalid", kind="invalid"
            )
        data = await self._request(credential, "GET", "/user")
        login = self._object(data).get("login")
        if not isinstance(login, str) or not login:
            raise HubApplicationError(
                "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
            )
        return login

    async def installation_account(self, installation_id: int) -> str:
        login, _ = await self._installation_account_details(installation_id)
        return login

    async def _installation_account_details(self, installation_id: int) -> tuple[str, str]:
        if (
            isinstance(installation_id, bool)
            or not isinstance(installation_id, int)
            or not 1 <= installation_id <= 9_223_372_036_854_775_807
        ):
            raise HubApplicationError(
                "connector_credential_invalid", "GitHub installation is invalid", kind="invalid"
            )
        client = httpx.AsyncClient(base_url=self.api_url, timeout=20.0)
        try:
            response = await client.get(
                f"/app/installations/{installation_id}",
                headers=self._app_headers(),
            )
        except httpx.HTTPError as error:
            raise HubApplicationError(
                "provider_unavailable", "GitHub is unavailable", kind="unavailable"
            ) from error
        finally:
            await client.aclose()
        self._check(response)
        try:
            installation = self._object(response.json())
        except ValueError as error:
            raise self._invalid_response() from error
        account = installation.get("account")
        if not isinstance(account, dict):
            raise self._invalid_response()
        login = account.get("login")
        account_type = account.get("type")
        if not isinstance(login, str) or not login or account_type not in {"User", "Organization"}:
            raise self._invalid_response()
        return login, account_type

    async def _repository_creation_path(self, credential: ProviderCredential, account: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", account):
            raise HubApplicationError(
                "connector_account_invalid", "GitHub account is invalid", kind="invalid"
            )
        if credential.installation_id is None:
            return "/user/repos"
        installation_account, account_type = await self._installation_account_details(
            credential.installation_id
        )
        if installation_account.casefold() != account.casefold():
            raise HubApplicationError(
                "connector_account_mismatch",
                "GitHub installation does not match the connected account",
                kind="conflict",
            )
        if account_type == "Organization":
            return f"/orgs/{quote(installation_account, safe='')}/repos"
        return "/user/repos"

    async def list_repositories(
        self, credential: ProviderCredential
    ) -> tuple[GitHubRepository, ...]:
        client, headers = await self._client(credential)
        installation_credential = credential.installation_id is not None
        path = "/installation/repositories" if installation_credential else "/user/repos"
        found: list[GitHubRepository] = []
        async with client:
            for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
                response = await client.get(
                    path,
                    headers=headers,
                    params={
                        "per_page": 100,
                        "page": page,
                        **(
                            {"sort": "created", "direction": "asc"}
                            if installation_credential
                            else {
                                "affiliation": "owner,collaborator,organization_member",
                                "sort": "full_name",
                            }
                        ),
                    },
                )
                self._check(response)
                data = response.json()
                if installation_credential:
                    repositories = data.get("repositories") if isinstance(data, dict) else None
                else:
                    repositories = data
                if not isinstance(repositories, list):
                    raise self._invalid_response()
                for item in repositories:
                    if not isinstance(item, dict):
                        raise self._invalid_response()
                    owner = item.get("full_name")
                    repo_id = item.get("id")
                    url = item.get("html_url")
                    branch = item.get("default_branch")
                    private = item.get("private")
                    description = item.get("description")
                    if (
                        isinstance(owner, str)
                        and isinstance(repo_id, int)
                        and not isinstance(repo_id, bool)
                        and repo_id > 0
                        and isinstance(url, str)
                        and isinstance(branch, str)
                        and isinstance(private, bool)
                        and (description is None or isinstance(description, str))
                    ):
                        found.append(
                            GitHubRepository(
                                provider_repository_id=str(repo_id),
                                slug=owner.casefold(),
                                web_url=url,
                                default_branch=branch or "main",
                                private=private,
                                description=description,
                            )
                        )
                    else:
                        raise self._invalid_response()
                if len(repositories) < 100:
                    break
            else:
                raise self._list_too_large()
        return tuple(found)

    async def create_private_repository(
        self,
        credential: ProviderCredential,
        account: str,
        name: str,
        description: str | None,
    ) -> GitHubRepository:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name):
            raise HubApplicationError(
                "repository_name_invalid", "Repository name is invalid", kind="invalid"
            )
        data = await self._request(
            credential,
            "POST",
            await self._repository_creation_path(credential, account),
            json={"name": name, "private": True, "description": description or ""},
            expected={201},
        )
        if not isinstance(data, dict):
            raise self._invalid_response()
        repository_id = data.get("id")
        slug = data.get("full_name")
        web_url = data.get("html_url")
        default_branch = data.get("default_branch")
        private = data.get("private")
        if (
            isinstance(repository_id, bool)
            or not isinstance(repository_id, int)
            or repository_id < 1
            or not isinstance(slug, str)
            or not _REPOSITORY_PATH.fullmatch(slug)
            or not isinstance(web_url, str)
            or not isinstance(default_branch, str)
            or not default_branch
            or private is not True
        ):
            raise self._invalid_response()
        return GitHubRepository(
            provider_repository_id=str(repository_id),
            slug=slug.casefold(),
            web_url=web_url,
            default_branch=default_branch,
            private=True,
            description=description,
        )

    async def import_private_repository(
        self,
        credential: ProviderCredential,
        *,
        account: str,
        name: str,
        description: str | None,
        import_id: UUID,
        archive_sha256: str,
        files: tuple[SourceArchiveContent, ...],
    ) -> GitHubRepository:
        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", account)
            or not re.fullmatch(r"[0-9a-f]{64}", archive_sha256)
            or not isinstance(import_id, UUID)
            or not files
            or len(files) > 2_000
        ):
            raise HubApplicationError(
                "source_import_invalid", "Source import request is invalid", kind="invalid"
            )
        expected_slug = f"{account}/{name}".casefold()
        marker = f"[developers-hub-import:{import_id}:{archive_sha256}]"
        marker_path = ".developers-hub/source-import.json"
        if any(file.path == marker_path for file in files):
            raise HubApplicationError(
                "source_import_path_reserved",
                "The source archive contains a reserved import metadata path",
                kind="invalid",
            )
        content_bytes = sum(len(file.content) for file in files)
        if content_bytes > MAX_SOURCE_IMPORT_CONTENT_BYTES:
            raise self._archive_too_large()
        if len({file.path for file in files}) != len(files):
            raise HubApplicationError(
                "source_import_invalid", "Source import file paths are duplicated", kind="invalid"
            )

        existing = next(
            (
                repository
                for repository in await self.list_repositories(credential)
                if repository.slug.casefold() == expected_slug
            ),
            None,
        )
        if existing is None:
            repository_description = "\n\n".join(
                value for value in (description or "", marker) if value
            )
            try:
                created = await self._request(
                    credential,
                    "POST",
                    await self._repository_creation_path(credential, account),
                    json={
                        "name": name,
                        "private": True,
                        "description": repository_description,
                        "auto_init": False,
                    },
                    expected={201},
                )
            except HubApplicationError as error:
                if error.code not in {"provider_unavailable", "provider_request_invalid"}:
                    raise
                existing = next(
                    (
                        repository
                        for repository in await self.list_repositories(credential)
                        if repository.slug.casefold() == expected_slug
                    ),
                    None,
                )
                if (
                    existing is None
                    or not existing.private
                    or marker not in (existing.description or "")
                ):
                    raise
            else:
                created_repository = self._created_repository(created)
                if created_repository.slug.casefold() != expected_slug:
                    raise HubApplicationError(
                        "provider_repository_mismatch",
                        "GitHub created a repository outside the connected account",
                        kind="conflict",
                    )
                existing = created_repository
        if existing is None or not existing.private:
            raise HubApplicationError(
                "repository_name_conflict",
                "A private repository with this name is unavailable for source import",
                kind="conflict",
            )
        if existing.slug.casefold() != expected_slug:
            raise HubApplicationError(
                "provider_repository_mismatch",
                "GitHub repository does not match the connected account",
                kind="conflict",
            )

        if await self._import_marker_matches(
            credential, expected_slug, existing, marker_path, import_id, archive_sha256
        ):
            return existing
        if marker not in (existing.description or ""):
            raise HubApplicationError(
                "repository_name_conflict",
                "A repository with this name already exists and is not this import",
                kind="conflict",
            )
        if await self._branch_exists(credential, expected_slug, existing.default_branch):
            raise HubApplicationError(
                "repository_name_conflict",
                "The target repository has commits unrelated to this source import",
                kind="conflict",
            )

        tree_entries: list[dict[str, object]] = []
        for source_file in files:
            blob = await self._request(
                credential,
                "POST",
                f"/repos/{expected_slug}/git/blobs",
                json={
                    "content": base64.b64encode(source_file.content).decode("ascii"),
                    "encoding": "base64",
                },
                expected={201},
            )
            blob_sha = self._required_string(self._object(blob).get("sha"))
            if not re.fullmatch(r"[0-9a-f]{40,64}", blob_sha):
                raise self._invalid_response()
            tree_entries.append(
                {
                    "path": source_file.path,
                    "mode": "100755" if source_file.executable else "100644",
                    "type": "blob",
                    "sha": blob_sha,
                }
            )
        marker_content = json.dumps(
            {"import_id": str(import_id), "archive_sha256": archive_sha256},
            sort_keys=True,
            separators=(",", ":"),
        )
        marker_blob = await self._request(
            credential,
            "POST",
            f"/repos/{expected_slug}/git/blobs",
            json={"content": marker_content, "encoding": "utf-8"},
            expected={201},
        )
        marker_sha = self._required_string(self._object(marker_blob).get("sha"))
        if not re.fullmatch(r"[0-9a-f]{40,64}", marker_sha):
            raise self._invalid_response()
        tree_entries.append(
            {"path": marker_path, "mode": "100644", "type": "blob", "sha": marker_sha}
        )
        tree = await self._request(
            credential,
            "POST",
            f"/repos/{expected_slug}/git/trees",
            json={"tree": tree_entries},
            expected={201},
        )
        tree_sha = self._required_string(self._object(tree).get("sha"))
        commit = await self._request(
            credential,
            "POST",
            f"/repos/{expected_slug}/git/commits",
            json={
                "message": f"Import source archive {archive_sha256[:12]}",
                "tree": tree_sha,
                "parents": [],
            },
            expected={201},
        )
        commit_sha = self._required_string(self._object(commit).get("sha"))
        try:
            await self._request(
                credential,
                "POST",
                f"/repos/{expected_slug}/git/refs",
                json={"ref": f"refs/heads/{existing.default_branch}", "sha": commit_sha},
                expected={201},
            )
        except HubApplicationError as error:
            if error.code not in {"provider_unavailable", "provider_request_invalid"}:
                raise
            if not await self._import_marker_matches(
                credential, expected_slug, existing, marker_path, import_id, archive_sha256
            ):
                raise
        try:
            await self._request(
                credential,
                "PATCH",
                f"/repos/{expected_slug}",
                json={"description": description or ""},
            )
        except HubApplicationError:
            # The imported commit is complete and recoverable through its marker file.
            # A restricted token may not be allowed to clean up repository metadata.
            pass
        return existing

    async def create_configuration_pull_request(
        self,
        credential: ProviderCredential,
        *,
        repository: str,
        default_branch: str,
        branch: str,
        title: str,
        body: str,
        files: tuple[SourceArchiveContent, ...],
    ) -> GitHubPullRequest:
        """Publish generated files on a new branch without replacing customer files."""
        if (
            not _REPOSITORY_PATH.fullmatch(repository)
            or ".." in repository
            or not default_branch
            or len(default_branch) > 255
            or not re.fullmatch(r"developers-hub/config-[0-9a-f]{16,64}", branch)
            or not title.strip()
            or len(title) > 256
            or len(body) > 5_000
            or not files
            or len({item.path for item in files}) != len(files)
        ):
            raise HubApplicationError(
                "configuration_pull_request_invalid",
                "Generated repository configuration is invalid",
                kind="invalid",
            )
        for item in files:
            if (
                not item.path
                or item.path.startswith("/")
                or "\\" in item.path
                or any(part in {"", ".", ".."} for part in item.path.split("/"))
                or any(ord(char) < 32 or ord(char) == 127 for char in item.path)
                or not isinstance(item.content, bytes)
                or not item.content
            ):
                raise HubApplicationError(
                    "configuration_pull_request_invalid",
                    "Generated repository configuration is invalid",
                    kind="invalid",
                )

        owner = repository.split("/", 1)[0]
        base_ref = self._object(
            await self._request(
                credential,
                "GET",
                f"/repos/{repository}/git/ref/heads/{quote(default_branch, safe='/')}",
            )
        )
        base_object = base_ref.get("object")
        base_sha = base_object.get("sha") if isinstance(base_object, dict) else None
        if not isinstance(base_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", base_sha):
            raise self._invalid_response()
        base_commit = self._object(
            await self._request(credential, "GET", f"/repos/{repository}/git/commits/{base_sha}")
        )
        base_tree = base_commit.get("tree")
        base_tree_sha = base_tree.get("sha") if isinstance(base_tree, dict) else None
        if not isinstance(base_tree_sha, str) or not re.fullmatch(
            r"[0-9a-f]{40,64}", base_tree_sha
        ):
            raise self._invalid_response()

        existing_pr = await self._configuration_pull_request(credential, repository, owner, branch)
        base_tree_data = self._object(
            await self._request(
                credential,
                "GET",
                f"/repos/{repository}/git/trees/{base_tree_sha}",
                params={"recursive": "1"},
            )
        )
        entries = base_tree_data.get("tree")
        if base_tree_data.get("truncated") is True or not isinstance(entries, list):
            raise self._invalid_response()
        existing_paths = {
            cast(str, row.get("path"))
            for row in entries
            if isinstance(row, dict) and isinstance(row.get("path"), str)
        }
        try:
            branch_ref = self._object(
                await self._request(
                    credential,
                    "GET",
                    f"/repos/{repository}/git/ref/heads/{quote(branch, safe='/')}",
                )
            )
        except HubApplicationError as error:
            if error.code != "provider_resource_not_found":
                raise
            branch_ref = {}
        branch_object = branch_ref.get("object")
        branch_sha = branch_object.get("sha") if isinstance(branch_object, dict) else None
        if branch_sha is not None:
            if not isinstance(branch_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", branch_sha):
                raise self._invalid_response()
            if not await self._configuration_branch_matches(
                credential, repository, base_sha, branch_sha, files, existing_paths
            ):
                raise HubApplicationError(
                    "configuration_branch_conflict",
                    "The generated configuration branch already exists with different content",
                    kind="conflict",
                )
            if existing_pr is not None and existing_pr.head_commit_sha != branch_sha:
                raise HubApplicationError(
                    "configuration_branch_conflict",
                    "The open configuration pull request no longer matches its branch",
                    kind="conflict",
                )
            if existing_pr is not None:
                return existing_pr
        else:
            if existing_pr is not None:
                raise self._invalid_response()
            tree_entries: list[dict[str, object]] = []
            for item in files:
                blob = self._object(
                    await self._request(
                        credential,
                        "POST",
                        f"/repos/{repository}/git/blobs",
                        json={
                            "content": base64.b64encode(item.content).decode("ascii"),
                            "encoding": "base64",
                        },
                        expected={201},
                    )
                )
                blob_sha = self._required_string(blob.get("sha"))
                if not re.fullmatch(r"[0-9a-f]{40,64}", blob_sha):
                    raise self._invalid_response()
                tree_entries.append(
                    {"path": item.path, "mode": "100644", "type": "blob", "sha": blob_sha}
                )
            tree = self._object(
                await self._request(
                    credential,
                    "POST",
                    f"/repos/{repository}/git/trees",
                    json={"base_tree": base_tree_sha, "tree": tree_entries},
                    expected={201},
                )
            )
            tree_sha = self._required_string(tree.get("sha"))
            commit = self._object(
                await self._request(
                    credential,
                    "POST",
                    f"/repos/{repository}/git/commits",
                    json={"message": title, "tree": tree_sha, "parents": [base_sha]},
                    expected={201},
                )
            )
            branch_sha = self._required_string(commit.get("sha"))
            if not re.fullmatch(r"[0-9a-f]{40,64}", branch_sha):
                raise self._invalid_response()
            await self._request(
                credential,
                "POST",
                f"/repos/{repository}/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": branch_sha},
                expected={201},
            )

        try:
            data = await self._request(
                credential,
                "POST",
                f"/repos/{repository}/pulls",
                json={"title": title, "body": body, "head": branch, "base": default_branch},
                expected={201},
            )
        except HubApplicationError as error:
            if error.code not in {"provider_unavailable", "provider_request_invalid"}:
                raise
            recovered = await self._configuration_pull_request(
                credential, repository, owner, branch
            )
            if recovered is None:
                raise
            return recovered
        return self._pull_request(self._object(data))

    async def _configuration_pull_request(
        self, credential: ProviderCredential, repository: str, owner: str, branch: str
    ) -> GitHubPullRequest | None:
        data = await self._request(
            credential,
            "GET",
            f"/repos/{repository}/pulls",
            params={"head": f"{owner}:{branch}", "state": "all", "per_page": 100},
        )
        if not isinstance(data, list):
            raise self._invalid_response()
        rows: list[GitHubPullRequest] = []
        for item in data:
            if not isinstance(item, dict):
                raise self._invalid_response()
            rows.append(self._pull_request(item))
        matches = [item for item in rows if item.head_branch == branch]
        if len(matches) > 1:
            raise self._invalid_response()
        if not matches:
            return None
        if matches[0].state != "open":
            raise HubApplicationError(
                "configuration_pull_request_closed",
                "The existing configuration pull request is closed",
                kind="conflict",
            )
        return matches[0]

    async def _configuration_branch_matches(
        self,
        credential: ProviderCredential,
        repository: str,
        base_sha: str,
        branch_sha: str,
        files: tuple[SourceArchiveContent, ...],
        existing_paths: set[str],
    ) -> bool:
        commit = self._object(
            await self._request(credential, "GET", f"/repos/{repository}/git/commits/{branch_sha}")
        )
        parents = commit.get("parents")
        if (
            not isinstance(parents, list)
            or len(parents) != 1
            or not isinstance(parents[0], dict)
            or parents[0].get("sha") != base_sha
        ):
            return False
        tree = commit.get("tree")
        tree_sha = tree.get("sha") if isinstance(tree, dict) else None
        if not isinstance(tree_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", tree_sha):
            raise self._invalid_response()
        data = self._object(
            await self._request(
                credential,
                "GET",
                f"/repos/{repository}/git/trees/{tree_sha}",
                params={"recursive": "1"},
            )
        )
        entries = data.get("tree")
        if data.get("truncated") is True or not isinstance(entries, list):
            raise self._invalid_response()
        comparison = self._object(
            await self._request(
                credential,
                "GET",
                f"/repos/{repository}/compare/{base_sha}...{branch_sha}",
            )
        )
        changed_files = comparison.get("files")
        if comparison.get("total_commits") != 1 or not isinstance(changed_files, list):
            return False
        expected_statuses = {
            item.path: ("modified" if item.path in existing_paths else "added") for item in files
        }
        actual_statuses: dict[str, str] = {}
        for changed in changed_files:
            if not isinstance(changed, dict):
                raise self._invalid_response()
            name, status = changed.get("filename"), changed.get("status")
            if not isinstance(name, str) or status not in {"added", "modified"}:
                return False
            actual_statuses[name] = status
        if actual_statuses != expected_statuses or len(changed_files) != len(expected_statuses):
            return False
        by_path = {
            row.get("path"): row
            for row in entries
            if isinstance(row, dict) and isinstance(row.get("path"), str)
        }
        for source_file in files:
            entry = by_path.get(source_file.path)
            blob_sha = entry.get("sha") if isinstance(entry, dict) else None
            if not isinstance(blob_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", blob_sha):
                return False
            blob = self._object(
                await self._request(credential, "GET", f"/repos/{repository}/git/blobs/{blob_sha}")
            )
            content, encoding = blob.get("content"), blob.get("encoding")
            if not isinstance(content, str) or encoding != "base64":
                raise self._invalid_response()
            try:
                actual = base64.b64decode(content, validate=False)
            except ValueError as error:
                raise self._invalid_response() from error
            if actual != source_file.content:
                return False
        return True

    @classmethod
    def _created_repository(cls, data: dict[str, object] | list[object]) -> GitHubRepository:
        row = cls._object(data)
        repository_id = row.get("id")
        slug = row.get("full_name")
        description = row.get("description")
        branch = row.get("default_branch")
        private = row.get("private")
        if (
            isinstance(repository_id, bool)
            or not isinstance(repository_id, int)
            or repository_id < 1
            or not isinstance(slug, str)
            or not _REPOSITORY_PATH.fullmatch(slug)
            or not isinstance(private, bool)
            or not private
            or (description is not None and not isinstance(description, str))
            or (branch is not None and not isinstance(branch, str))
        ):
            raise cls._invalid_response()
        return GitHubRepository(
            provider_repository_id=str(repository_id),
            slug=slug.casefold(),
            web_url=cls._https(row.get("html_url")),
            default_branch=branch or "main",
            private=True,
            description=description,
        )

    async def _branch_exists(
        self, credential: ProviderCredential, repository: str, branch: str
    ) -> bool:
        encoded_branch = quote(branch, safe="")
        try:
            await self._request(credential, "GET", f"/repos/{repository}/branches/{encoded_branch}")
        except HubApplicationError as error:
            if error.code == "provider_resource_not_found":
                return False
            raise
        return True

    async def _import_marker_matches(
        self,
        credential: ProviderCredential,
        repository: str,
        info: GitHubRepository,
        marker_path: str,
        import_id: UUID,
        archive_sha256: str,
    ) -> bool:
        try:
            data = await self._request(
                credential,
                "GET",
                f"/repos/{repository}/contents/{marker_path}",
                params={"ref": info.default_branch},
            )
        except HubApplicationError as error:
            if error.code == "provider_resource_not_found":
                return False
            raise
        row = self._object(data)
        content = row.get("content")
        encoding = row.get("encoding")
        if not isinstance(content, str) or encoding != "base64":
            raise self._invalid_response()
        try:
            marker = json.loads(base64.b64decode(content, validate=False))
        except (ValueError, json.JSONDecodeError) as error:
            raise self._invalid_response() from error
        return isinstance(marker, dict) and marker == {
            "import_id": str(import_id),
            "archive_sha256": archive_sha256,
        }

    async def list_pull_requests(
        self, credential: ProviderCredential, repository: str, state: str = "open"
    ) -> tuple[GitHubPullRequest, ...]:
        if state not in {"open", "closed", "all"}:
            raise HubApplicationError(
                "pull_request_state_invalid", "Pull request state is invalid", kind="invalid"
            )
        rows: list[GitHubPullRequest] = []
        for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
            data = await self._request(
                credential,
                "GET",
                f"/repos/{repository}/pulls",
                params={"state": state, "per_page": 100, "page": page},
            )
            if not isinstance(data, list):
                raise self._invalid_response()
            for item in data:
                if not isinstance(item, dict):
                    raise self._invalid_response()
                rows.append(self._pull_request(item))
            if len(data) < 100:
                break
        else:
            raise self._list_too_large()
        return tuple(rows)

    async def list_branches(
        self, credential: ProviderCredential, repository: str
    ) -> tuple[GitHubBranch, ...]:
        branches: list[GitHubBranch] = []
        for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
            data = await self._request(
                credential,
                "GET",
                f"/repos/{repository}/branches",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(data, list):
                raise self._invalid_response()
            for item in data:
                if not isinstance(item, dict):
                    raise self._invalid_response()
                commit = item.get("commit")
                if not isinstance(commit, dict):
                    raise self._invalid_response()
                sha = self._required_string(commit.get("sha"))
                if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", sha):
                    raise self._invalid_response()
                branches.append(
                    GitHubBranch(name=self._required_string(item.get("name")), commit_sha=sha)
                )
            if len(data) < 100:
                break
        else:
            raise self._list_too_large()
        return tuple(branches)

    @staticmethod
    def _list_too_large() -> HubApplicationError:
        return HubApplicationError(
            "provider_list_too_large",
            "GitHub collection exceeds the supported pagination limit",
            kind="response_too_large",
        )

    async def get_pull_request(
        self, credential: ProviderCredential, repository: str, number: int
    ) -> GitHubPullRequest:
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise HubApplicationError(
                "pull_request_invalid", "Pull request number is invalid", kind="invalid"
            )
        data = await self._request(credential, "GET", f"/repos/{repository}/pulls/{number}")
        return self._pull_request(self._object(data))

    async def get_pull_request_review_status(
        self, credential: ProviderCredential, repository: str, number: int
    ) -> GitHubPullRequestReviewStatus:
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise HubApplicationError(
                "pull_request_invalid", "Pull request number is invalid", kind="invalid"
            )
        row = self._object(
            await self._request(credential, "GET", f"/repos/{repository}/pulls/{number}")
        )
        pull_request = self._pull_request(row)
        base = row.get("base")
        base_branch = base.get("ref") if isinstance(base, dict) else None
        merged = row.get("merged")
        if not isinstance(base_branch, str) or not base_branch or not isinstance(merged, bool):
            raise self._invalid_response()
        if merged and pull_request.state != "closed":
            raise self._invalid_response()

        latest_reviews: dict[str, tuple[datetime, int, str, str | None]] = {}
        sequence = 0
        for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
            data = await self._request(
                credential,
                "GET",
                f"/repos/{repository}/pulls/{number}/reviews",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(data, list):
                raise self._invalid_response()
            for review in data:
                if not isinstance(review, dict):
                    raise self._invalid_response()
                reviewer = review.get("user")
                login = reviewer.get("login") if isinstance(reviewer, dict) else None
                state = review.get("state")
                submitted_at = review.get("submitted_at")
                commit_id = review.get("commit_id")
                if not isinstance(state, str) or (
                    commit_id is not None and not isinstance(commit_id, str)
                ):
                    raise self._invalid_response()
                sequence += 1
                if not isinstance(login, str) or not login or submitted_at is None:
                    continue
                submitted = self._datetime(submitted_at)
                login = login.casefold()
                previous = latest_reviews.get(login)
                if previous is None or (submitted, sequence) > (previous[0], previous[1]):
                    latest_reviews[login] = (submitted, sequence, state, commit_id)
            if len(data) < 100:
                break
        else:
            raise self._list_too_large()
        approved_count = sum(
            state == "APPROVED" and commit_id == pull_request.head_commit_sha
            for _, _, state, commit_id in latest_reviews.values()
        )
        return GitHubPullRequestReviewStatus(
            number=pull_request.number,
            state=pull_request.state,
            merged=merged,
            base_branch=base_branch,
            head_branch=pull_request.head_branch,
            head_commit_sha=pull_request.head_commit_sha,
            approved_review_count=approved_count,
            web_url=pull_request.web_url,
            updated_at=pull_request.updated_at,
        )

    async def resolve_commit(
        self, credential: ProviderCredential, repository: str, ref: str
    ) -> GitHubCommit:
        if not ref or len(ref) > 255:
            raise HubApplicationError(
                "source_ref_invalid", "Source reference is invalid", kind="invalid"
            )
        data = await self._request(
            credential,
            "GET",
            f"/repos/{repository}/commits/{quote(ref, safe='')}",
        )
        sha = self._required_string(self._object(data).get("sha"))
        if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", sha):
            raise self._invalid_response()
        return GitHubCommit(sha=sha)

    async def get_source_archive(
        self, credential: ProviderCredential, repository: str, revision: SourceRevision
    ) -> GitHubSourceArchive:
        if (
            not isinstance(repository, str)
            or not _REPOSITORY_PATH.fullmatch(repository)
            or ".." in repository
            or not isinstance(revision, SourceRevision)
        ):
            raise HubApplicationError(
                "source_revision_invalid", "Source revision is invalid", kind="invalid"
            )
        encoded_repository = "/".join(quote(part, safe="") for part in repository.split("/"))
        client, headers = await self._client(credential)
        chunks: list[bytes] = []
        size = 0
        current_url = f"/repos/{encoded_repository}/zipball/{revision.commit_sha}"
        allowed_hosts = {urlsplit(self.api_url).hostname, "codeload.github.com"}
        try:
            async with client:
                for redirect_count in range(6):
                    async with client.stream(
                        "GET", current_url, headers=headers, follow_redirects=False
                    ) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if location is None:
                                raise self._invalid_response()
                            destination = urljoin(str(response.url), location)
                            parsed_destination = urlsplit(destination)
                            try:
                                destination_port = parsed_destination.port
                            except ValueError as error:
                                raise self._invalid_response() from error
                            if (
                                parsed_destination.scheme != "https"
                                or parsed_destination.hostname not in allowed_hosts
                                or parsed_destination.username is not None
                                or parsed_destination.password is not None
                                or destination_port not in {None, 443}
                            ):
                                raise self._invalid_response()
                            if redirect_count == 5:
                                raise self._invalid_response()
                            response_origin = (
                                response.url.scheme,
                                response.url.host,
                                response.url.port or 443,
                            )
                            destination_origin = (
                                parsed_destination.scheme,
                                parsed_destination.hostname,
                                destination_port or 443,
                            )
                            current_url = destination
                            # The connector token is only valid for the configured API
                            # origin. An allowed archive host never receives it.
                            if destination_origin != response_origin:
                                headers = {}
                            continue

                        self._check(response)
                        if (
                            response.url.scheme != "https"
                            or response.url.host not in allowed_hosts
                            or response.url.port not in {None, 443}
                        ):
                            raise self._invalid_response()
                        content_length = response.headers.get("content-length")
                        if content_length is not None:
                            try:
                                if int(content_length) > MAX_SOURCE_ARCHIVE_BYTES:
                                    raise self._archive_too_large()
                            except ValueError as error:
                                raise self._invalid_response() from error
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > MAX_SOURCE_ARCHIVE_BYTES:
                                raise self._archive_too_large()
                            chunks.append(chunk)
                        break
                else:
                    raise self._invalid_response()
        except httpx.HTTPError as error:
            raise HubApplicationError(
                "provider_unavailable", "GitHub is unavailable", kind="unavailable"
            ) from error
        content = b"".join(chunks)
        self._validate_source_archive(content)
        return GitHubSourceArchive(source_revision=revision, content=content)

    @classmethod
    def _validate_source_archive(cls, content: bytes) -> None:
        if not content or len(content) > MAX_SOURCE_ARCHIVE_BYTES:
            raise cls._invalid_response()
        try:
            with ZipFile(BytesIO(content)) as archive:
                entries = archive.infolist()
                if not entries or len(entries) > _MAX_ARCHIVE_FILES:
                    raise cls._invalid_response()
                root: str | None = None
                path_types: dict[str, int] = {}
                expanded_size = 0
                file_count = 0
                for entry in entries:
                    name = entry.filename
                    if (
                        not name
                        or "\\" in name
                        or "\x00" in name
                        or ":" in name
                        or name.startswith("/")
                        or any(ord(char) < 32 or ord(char) == 127 for char in name)
                    ):
                        raise cls._invalid_response()
                    parts = name.rstrip("/").split("/")
                    if (
                        not parts
                        or any(part in {"", ".", ".."} for part in parts)
                        or (root is not None and parts[0] != root)
                    ):
                        raise cls._invalid_response()
                    root = parts[0]
                    if len(parts) == 1 and not entry.is_dir():
                        raise cls._invalid_response()
                    canonical_path = "/".join(parts)
                    is_directory = entry.is_dir()
                    if canonical_path in path_types or any(
                        path_types.get("/".join(parts[:index])) == stat.S_IFREG
                        for index in range(1, len(parts))
                    ):
                        raise cls._invalid_response()
                    mode = entry.external_attr >> 16
                    file_type = stat.S_IFMT(mode)
                    if file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
                        raise cls._invalid_response()
                    if (file_type == stat.S_IFDIR) != is_directory and file_type != 0:
                        raise cls._invalid_response()
                    if not is_directory and any(
                        path.startswith(canonical_path + "/") for path in path_types
                    ):
                        raise cls._invalid_response()
                    path_types[canonical_path] = stat.S_IFDIR if is_directory else stat.S_IFREG
                    if is_directory:
                        continue
                    file_count += 1
                    if entry.file_size > _MAX_ARCHIVE_FILE_BYTES:
                        raise cls._archive_too_large()
                    expanded_size += entry.file_size
                    if expanded_size > _MAX_ARCHIVE_EXPANDED_BYTES:
                        raise cls._archive_too_large()
                    actual_size = 0
                    with archive.open(entry) as source_file:
                        while chunk := source_file.read(64 * 1024):
                            actual_size += len(chunk)
                            if actual_size > _MAX_ARCHIVE_FILE_BYTES:
                                raise cls._archive_too_large()
                    if actual_size != entry.file_size:
                        raise cls._invalid_response()
                if file_count == 0:
                    raise cls._invalid_response()
        except (
            BadZipFile,
            EOFError,
            NotImplementedError,
            OSError,
            RuntimeError,
            ValueError,
            zlib.error,
        ) as error:
            raise cls._invalid_response() from error

    @staticmethod
    def _archive_too_large() -> HubApplicationError:
        return HubApplicationError(
            "source_archive_too_large",
            "Repository source exceeds size limits",
            kind="response_too_large",
        )

    @classmethod
    def _pull_request(cls, row: dict[str, object]) -> GitHubPullRequest:
        head = row.get("head")
        if not isinstance(head, dict):
            raise cls._invalid_response()
        number = row.get("number")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise cls._invalid_response()
        state = row.get("state")
        if state == "open":
            parsed_state = "open"
        elif state == "closed":
            parsed_state = "closed"
        else:
            raise cls._invalid_response()
        commit_sha = head.get("sha")
        if not isinstance(commit_sha, str) or not re.fullmatch(r"[0-9a-f]{40,64}", commit_sha):
            raise cls._invalid_response()
        return GitHubPullRequest(
            number=number,
            title=cls._required_string(row.get("title")),
            state=cast(Literal["open", "closed"], parsed_state),
            head_branch=cls._required_string(head.get("ref")),
            head_commit_sha=commit_sha,
            web_url=cls._https(row.get("html_url")),
            created_at=cls._datetime(row.get("created_at")),
            updated_at=cls._datetime(row.get("updated_at")),
        )

    async def list_workflows(
        self, credential: ProviderCredential, repository: str
    ) -> tuple[GitHubWorkflow, ...]:
        rows: list[GitHubWorkflow] = []
        for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
            data = await self._request(
                credential,
                "GET",
                f"/repos/{repository}/actions/workflows",
                params={"per_page": 100, "page": page},
            )
            items = self._items(data, "workflows")
            rows.extend(self._workflow(row) for row in items)
            if len(items) < 100:
                break
        else:
            raise self._list_too_large()
        return tuple(rows)

    async def list_workflow_runs(
        self, credential: ProviderCredential, repository: str, workflow_id: str | None
    ) -> tuple[GitHubWorkflowRun, ...]:
        path = (
            f"/repos/{repository}/actions/runs"
            if workflow_id is None
            else (f"/repos/{repository}/actions/workflows/{workflow_id}/runs")
        )
        rows: list[GitHubWorkflowRun] = []
        for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
            data = await self._request(
                credential, "GET", path, params={"per_page": 100, "page": page}
            )
            items = self._items(data, "workflow_runs")
            rows.extend(self._workflow_run(row) for row in items)
            if len(items) < 100:
                break
        else:
            raise self._list_too_large()
        return tuple(rows)

    async def get_workflow_run(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> GitHubWorkflowRun:
        data = await self._request(credential, "GET", f"/repos/{repository}/actions/runs/{run_id}")
        return self._workflow_run(self._object(data))

    async def get_workflow_logs(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> tuple[tuple[str, str], ...]:
        client, headers = await self._client(credential, follow_redirects=True)
        chunks: list[bytes] = []
        size = 0
        async with client:
            async with client.stream(
                "GET", f"/repos/{repository}/actions/runs/{run_id}/logs", headers=headers
            ) as response:
                self._check(response)
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > 25_000_000:
                        raise HubApplicationError(
                            "workflow_logs_too_large",
                            "Workflow logs exceed the size limit",
                            kind="response_too_large",
                        )
                    chunks.append(chunk)
        try:
            with ZipFile(BytesIO(b"".join(chunks))) as archive:
                logs = []
                expanded_size = 0
                for name in archive.namelist():
                    if name.endswith("/"):
                        continue
                    info = archive.getinfo(name)
                    expanded_size += info.file_size
                    if expanded_size > 25_000_000:
                        raise HubApplicationError(
                            "workflow_logs_too_large",
                            "Workflow logs exceed the size limit",
                            kind="response_too_large",
                        )
                    data = archive.read(name)
                    logs.append((name, data.decode("utf-8", errors="replace")))
                return tuple(logs)
        except (BadZipFile, OSError) as error:
            raise self._invalid_response() from error

    async def trigger_workflow(
        self,
        credential: ProviderCredential,
        repository: str,
        workflow_id: str,
        branch: str,
        inputs: dict[str, str],
    ) -> None:
        await self._request(
            credential,
            "PUT",
            f"/repos/{repository}/actions/workflows/{workflow_id}/dispatches",
            json={"ref": branch, "inputs": inputs},
            expected={204},
        )

    async def retry_workflow(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> None:
        await self._request(
            credential,
            "POST",
            f"/repos/{repository}/actions/runs/{run_id}/rerun",
            expected={201},
        )

    async def cancel_workflow(
        self, credential: ProviderCredential, repository: str, run_id: str
    ) -> None:
        await self._request(
            credential,
            "POST",
            f"/repos/{repository}/actions/runs/{run_id}/cancel",
            expected={202},
        )

    async def configure_deployment_environment(
        self,
        credential: ProviderCredential,
        repository: str,
        environment: GitHubDeploymentEnvironment,
    ) -> None:
        if not isinstance(environment, GitHubDeploymentEnvironment):
            raise HubApplicationError(
                "deployment_environment_invalid",
                "GitHub deployment environment configuration is invalid",
                kind="invalid",
            )
        owner, repository_name = self._repository_path(repository)
        base = f"/repos/{quote(owner, safe='')}/{quote(repository_name, safe='')}"
        environment_path = f"{base}/environments/{quote(environment.name, safe='')}"
        try:
            existing = self._object(await self._request(credential, "GET", environment_path))
        except HubApplicationError as error:
            if error.code != "provider_resource_not_found":
                raise
            existing = None

        reviewer_rows = self._environment_reviewers(existing)
        existing_user_ids: set[int] = {
            reviewer_id
            for row in reviewer_rows
            if row.get("type") == "User"
            if isinstance((reviewer_id := row.get("id")), int) and not isinstance(reviewer_id, bool)
        }
        reviewer_ids = existing_user_ids | set(environment.required_reviewer_ids)
        prevent_self_review = self._environment_prevent_self_review(existing)
        if len(reviewer_ids) + sum(row.get("type") == "Team" for row in reviewer_rows) > 6:
            raise HubApplicationError(
                "deployment_environment_reviewers_conflict",
                "GitHub environment already has too many required reviewers",
                kind="conflict",
            )
        if (
            existing is None
            or reviewer_ids != existing_user_ids
            or (environment.name == "production" and not prevent_self_review)
        ):
            payload: dict[str, object] = {
                "wait_timer": self._environment_wait_timer(existing),
                "prevent_self_review": environment.name == "production" or prevent_self_review,
                "reviewers": [
                    *reviewer_rows,
                    *(
                        {"type": "User", "id": reviewer_id}
                        for reviewer_id in sorted(reviewer_ids - existing_user_ids)
                    ),
                ],
            }
            if existing is not None and isinstance(existing.get("deployment_branch_policy"), dict):
                payload["deployment_branch_policy"] = existing["deployment_branch_policy"]
            await self._request(
                credential,
                "PUT",
                environment_path,
                json=payload,
                expected={200},
            )

        public_key_response = self._object(
            await self._request(
                credential,
                "GET",
                f"{environment_path}/secrets/public-key",
            )
        )
        try:
            key_id = public_key_response["key_id"]
            public_key = public_key_response["key"]
            if not isinstance(key_id, str) or not key_id or not isinstance(public_key, str):
                raise ValueError
            public_key_bytes = base64.b64decode(public_key, validate=True)
            sealed_box = SealedBox(PublicKey(public_key_bytes))
        except (KeyError, TypeError, ValueError) as error:
            raise self._invalid_response() from error

        for secret in environment.secrets:
            encrypted_value = base64.b64encode(
                sealed_box.encrypt(secret.value.encode("utf-8"))
            ).decode("ascii")
            await self._request(
                credential,
                "PUT",
                f"{environment_path}/secrets/{quote(secret.name, safe='')}",
                json={"encrypted_value": encrypted_value, "key_id": key_id},
                expected={201, 204},
            )

    async def delete_deployment_environment_secret(
        self,
        credential: ProviderCredential,
        repository: str,
        environment: str,
        secret_name: str,
    ) -> None:
        if (
            not isinstance(environment, str)
            or environment not in {"development", "production"}
            or not isinstance(secret_name, str)
            or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,99}", secret_name)
        ):
            raise HubApplicationError(
                "deployment_secret_invalid",
                "GitHub deployment secret identity is invalid",
                kind="invalid",
            )
        owner, repository_name = self._repository_path(repository)
        path = (
            f"/repos/{quote(owner, safe='')}/{quote(repository_name, safe='')}"
            f"/environments/{quote(environment, safe='')}/secrets/{quote(secret_name, safe='')}"
        )
        await self._request(credential, "DELETE", path, expected={204, 404})

    @staticmethod
    def _repository_path(repository: str) -> tuple[str, str]:
        if not isinstance(repository, str):
            raise HubApplicationError(
                "provider_repository_invalid",
                "GitHub repository identity is invalid",
                kind="invalid",
            )
        parts = repository.split("/")
        if len(parts) != 2 or any(
            not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts
        ):
            raise HubApplicationError(
                "provider_repository_invalid",
                "GitHub repository identity is invalid",
                kind="invalid",
            )
        return parts[0], parts[1]

    @staticmethod
    def _environment_reviewers(existing: dict[str, object] | None) -> list[dict[str, object]]:
        if existing is None:
            return []
        protection_rules = existing.get("protection_rules", [])
        if not isinstance(protection_rules, list):
            raise GitHubProviderAdapter._invalid_response()
        reviewer_rule = next(
            (
                rule
                for rule in protection_rules
                if isinstance(rule, dict) and rule.get("type") == "required_reviewers"
            ),
            None,
        )
        reviewers = None if reviewer_rule is None else reviewer_rule.get("reviewers")
        if reviewers is None:
            return []
        if not isinstance(reviewers, list):
            raise GitHubProviderAdapter._invalid_response()
        normalized: list[dict[str, object]] = []
        for reviewer in reviewers:
            if not isinstance(reviewer, dict) or not isinstance(reviewer.get("reviewer"), dict):
                raise GitHubProviderAdapter._invalid_response()
            reviewer_type = reviewer.get("type")
            reviewer_id = reviewer["reviewer"].get("id")
            if (
                reviewer_type not in {"User", "Team"}
                or isinstance(reviewer_id, bool)
                or not isinstance(reviewer_id, int)
                or reviewer_id < 1
            ):
                raise GitHubProviderAdapter._invalid_response()
            normalized.append({"type": reviewer_type, "id": reviewer_id})
        return normalized

    @staticmethod
    def _environment_prevent_self_review(existing: dict[str, object] | None) -> bool:
        if existing is None:
            return False
        protection_rules = existing.get("protection_rules", [])
        if not isinstance(protection_rules, list):
            raise GitHubProviderAdapter._invalid_response()
        reviewer_rule = next(
            (
                rule
                for rule in protection_rules
                if isinstance(rule, dict) and rule.get("type") == "required_reviewers"
            ),
            None,
        )
        if reviewer_rule is None:
            return False
        prevent = reviewer_rule.get("prevent_self_review")
        if not isinstance(prevent, bool):
            raise GitHubProviderAdapter._invalid_response()
        return prevent

    @staticmethod
    def _environment_wait_timer(existing: dict[str, object] | None) -> int:
        if existing is None:
            return 0
        protection_rules = existing.get("protection_rules", [])
        if not isinstance(protection_rules, list):
            raise GitHubProviderAdapter._invalid_response()
        wait_rule = next(
            (
                rule
                for rule in protection_rules
                if isinstance(rule, dict) and rule.get("type") == "wait_timer"
            ),
            None,
        )
        wait_timer = 0 if wait_rule is None else wait_rule.get("wait_timer", 0)
        if (
            isinstance(wait_timer, bool)
            or not isinstance(wait_timer, int)
            or not 0 <= wait_timer <= 43_200
        ):
            raise GitHubProviderAdapter._invalid_response()
        return wait_timer

    async def list_deployments(
        self, credential: ProviderCredential, repository: str
    ) -> tuple[GitHubDeployment, ...]:
        rows: list[GitHubDeployment] = []
        for page in range(1, _MAX_GITHUB_LIST_PAGES + 1):
            data = await self._request(
                credential,
                "GET",
                f"/repos/{repository}/deployments",
                params={"per_page": 100, "page": page},
            )
            if not isinstance(data, list):
                raise self._invalid_response()
            for item in data:
                if not isinstance(item, dict):
                    raise self._invalid_response()
                deployment_id = self._identifier(item.get("id"))
                statuses = await self._request(
                    credential,
                    "GET",
                    f"/repos/{repository}/deployments/{deployment_id}/statuses",
                    params={"per_page": 1},
                )
                latest = statuses[0] if isinstance(statuses, list) and statuses else {}
                rows.append(self._deployment(item, latest if isinstance(latest, dict) else {}))
            if len(data) < 100:
                break
        else:
            raise self._list_too_large()
        return tuple(rows)

    async def get_deployment(
        self, credential: ProviderCredential, repository: str, deployment_id: str
    ) -> GitHubDeployment:
        item = self._object(
            await self._request(
                credential, "GET", f"/repos/{repository}/deployments/{deployment_id}"
            )
        )
        statuses = await self._request(
            credential,
            "GET",
            f"/repos/{repository}/deployments/{deployment_id}/statuses",
            params={"per_page": 1},
        )
        latest = statuses[0] if isinstance(statuses, list) and statuses else {}
        return self._deployment(item, latest if isinstance(latest, dict) else {})

    @classmethod
    def _workflow(cls, row: dict[str, object]) -> GitHubWorkflow:
        return GitHubWorkflow(
            id=cls._identifier(row.get("id")),
            name=cls._string(row.get("name")),
            path=cls._string(row.get("path")),
            state=cls._string(row.get("state")),
            html_url=cls._https(row.get("html_url")),
        )

    @classmethod
    def _workflow_run(cls, row: dict[str, object]) -> GitHubWorkflowRun:
        display_title = cls._optional_string(row.get("display_title"))
        operation_id = None
        build_id = None
        deployment_id = None
        if display_title is not None:
            match = _DEVELOPERS_HUB_BUILD_TITLE.fullmatch(display_title)
            if match is not None:
                try:
                    operation_id, build_id = (UUID(value) for value in match.groups())
                except ValueError:
                    pass
            else:
                match = _DEVELOPERS_HUB_DEPLOYMENT_TITLE.fullmatch(display_title)
                if match is not None:
                    try:
                        operation_id, deployment_id = (UUID(value) for value in match.groups())
                    except ValueError:
                        pass
        return GitHubWorkflowRun(
            id=cls._identifier(row.get("id")),
            workflow_id=cls._identifier(row.get("workflow_id")),
            workflow_name=cls._string(row.get("name")),
            display_title=display_title,
            operation_id=operation_id,
            build_id=build_id,
            deployment_id=deployment_id,
            status=cls._string(row.get("status")),
            conclusion=cls._optional_string(row.get("conclusion")),
            event=cls._string(row.get("event")),
            branch=cls._string(row.get("head_branch")),
            commit_sha=cls._string(row.get("head_sha")),
            web_url=cls._https(row.get("html_url")),
            created_at=cls._datetime(row.get("created_at")),
            updated_at=cls._datetime(row.get("updated_at")),
        )

    @classmethod
    def _deployment(cls, row: dict[str, object], latest: dict[str, object]) -> GitHubDeployment:
        created_at = cls._datetime(row.get("created_at"))
        developers_hub = None
        customer_deployment = None
        payload = row.get("payload")
        if isinstance(payload, dict) and "developers_hub" in payload:
            raw_reference = payload["developers_hub"]
            if not isinstance(raw_reference, dict):
                raise cls._invalid_response()
            try:
                if "deployment_id" in raw_reference:
                    customer_deployment = GitHubExternalDeploymentReference(
                        operation_id=UUID(cls._required_string(raw_reference.get("operation_id"))),
                        deployment_id=UUID(
                            cls._required_string(raw_reference.get("deployment_id"))
                        ),
                        build_id=UUID(cls._required_string(raw_reference.get("build_id"))),
                        workflow_run_id=cls._optional_string(raw_reference.get("workflow_run_id")),
                        environment_id=UUID(
                            cls._required_string(raw_reference.get("environment_id"))
                        ),
                        image_digest=cls._required_string(raw_reference.get("image_digest")),
                        endpoint_url=cls._required_string(raw_reference.get("endpoint_url")),
                        source_commit_sha=cls._required_string(
                            raw_reference.get("source_commit_sha")
                        ),
                        configuration_digest=cls._required_string(
                            raw_reference.get("configuration_digest")
                        ),
                        configuration_commit_sha=cls._required_string(
                            raw_reference.get("configuration_commit_sha")
                        ),
                    )
                else:
                    developers_hub = GitHubDeploymentReference(
                        operation_id=UUID(cls._required_string(raw_reference.get("operation_id"))),
                        build_id=UUID(cls._required_string(raw_reference.get("build_id"))),
                        workflow_run_id=cls._optional_string(raw_reference.get("workflow_run_id")),
                        source_commit_sha=cls._required_string(
                            raw_reference.get("source_commit_sha")
                        ),
                        configuration_digest=cls._required_string(
                            raw_reference.get("configuration_digest")
                        ),
                        configuration_commit_sha=cls._optional_string(
                            raw_reference.get("configuration_commit_sha")
                        ),
                        image_digest=cls._optional_string(raw_reference.get("image_digest")),
                    )
            except ValueError as error:
                raise cls._invalid_response() from error
        return GitHubDeployment(
            id=cls._identifier(row.get("id")),
            environment=cls._required_string(row.get("environment")),
            state=cls._required_string(latest.get("state")) if latest.get("state") else "queued",
            ref=cls._string(row.get("ref")),
            commit_sha=cls._string(row.get("sha")),
            web_url=cls._optional_https(latest.get("target_url")),
            created_at=created_at,
            updated_at=cls._datetime(latest.get("created_at"))
            if latest.get("created_at")
            else created_at,
            developers_hub=developers_hub,
            customer_deployment=customer_deployment,
        )

    @staticmethod
    def _identifier(value: object) -> str:
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
            return value
        raise GitHubProviderAdapter._invalid_response()

    @staticmethod
    def _string(value: object) -> str:
        return value if isinstance(value, str) else ""

    @staticmethod
    def _optional_string(value: object) -> str | None:
        return value if isinstance(value, str) else None

    @staticmethod
    def _required_string(value: object) -> str:
        if isinstance(value, str) and value.strip():
            return value
        raise GitHubProviderAdapter._invalid_response()

    @staticmethod
    def _https(value: object) -> str:
        if isinstance(value, str) and value.startswith("https://"):
            return value
        raise GitHubProviderAdapter._invalid_response()

    @classmethod
    def _optional_https(cls, value: object) -> str | None:
        return None if value is None else cls._https(value)

    @staticmethod
    def _datetime(value: object) -> datetime:
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    return parsed
            except ValueError:
                pass
        raise GitHubProviderAdapter._invalid_response()

    async def _request(
        self,
        credential: ProviderCredential,
        method: str,
        path: str,
        *,
        params: dict[str, str | int | bool] | None = None,
        json: dict[str, object] | None = None,
        expected: set[int] | None = None,
    ) -> dict[str, object] | list[object]:
        client, headers = await self._client(credential)
        async with client:
            try:
                response = await client.request(
                    method, path, headers=headers, params=params, json=json
                )
            except httpx.HTTPError as error:
                raise HubApplicationError(
                    "provider_unavailable", "GitHub is unavailable", kind="unavailable"
                ) from error
        self._check(response, expected)
        if response.status_code == 204:
            return {}
        try:
            data = response.json()
        except ValueError as error:
            raise self._invalid_response() from error
        if not isinstance(data, dict | list):
            raise self._invalid_response()
        return data

    async def _client(
        self, credential: ProviderCredential, *, follow_redirects: bool = False
    ) -> tuple[httpx.AsyncClient, dict[str, str]]:
        if not isinstance(credential, ProviderCredential):
            raise HubApplicationError(
                "connector_unavailable", "GitHub connector is unavailable", kind="unavailable"
            )
        if credential.access_token is not None:
            token = credential.access_token
        elif credential.installation_id is not None:
            token = await self._installation_access_token(credential.installation_id)
        else:
            raise HubApplicationError(
                "connector_unavailable", "GitHub connector is unavailable", kind="unavailable"
            )
        return httpx.AsyncClient(
            base_url=self.api_url, timeout=20.0, follow_redirects=follow_redirects
        ), {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def _installation_access_token(self, installation_id: int) -> str:
        if (
            isinstance(installation_id, bool)
            or not isinstance(installation_id, int)
            or not 1 <= installation_id <= 9_223_372_036_854_775_807
        ):
            raise HubApplicationError(
                "connector_credential_invalid", "GitHub installation is invalid", kind="invalid"
            )
        now = datetime.now(UTC)
        async with self._installation_token_lock:
            cached = self._installation_tokens.get(installation_id)
            if cached is not None and cached[1] > now + timedelta(minutes=1):
                return cached[0]
            client = httpx.AsyncClient(base_url=self.api_url, timeout=20.0)
            try:
                response = await client.post(
                    f"/app/installations/{installation_id}/access_tokens",
                    headers=self._app_headers(),
                )
            except httpx.HTTPError as error:
                raise HubApplicationError(
                    "provider_unavailable", "GitHub is unavailable", kind="unavailable"
                ) from error
            finally:
                await client.aclose()
            self._check(response, {201})
            try:
                payload = self._object(response.json())
                token = payload.get("token")
                expires_at = self._datetime(payload.get("expires_at"))
            except (HubApplicationError, ValueError) as error:
                raise self._invalid_response() from error
            if not isinstance(token, str) or not token or expires_at <= now:
                raise self._invalid_response()
            self._installation_tokens[installation_id] = (token, expires_at)
            return token

    def _app_headers(self) -> dict[str, str]:
        if self._app_id is None or self._private_key is None:
            raise HubApplicationError(
                "github_app_not_configured",
                "GitHub App authentication is not configured",
                kind="unavailable",
            )
        issued_at = int(time.time()) - 60
        header = self._base64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        claims = self._base64url(
            json.dumps(
                {"iat": issued_at, "exp": issued_at + 540, "iss": self._app_id},
                separators=(",", ":"),
            ).encode()
        )
        signing_input = f"{header}.{claims}".encode("ascii")
        signature = self._private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return {
            "Authorization": f"Bearer {header}.{claims}.{self._base64url(signature)}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    @staticmethod
    def _base64url(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

    @staticmethod
    def _check(response: httpx.Response, expected: set[int] | None = None) -> None:
        expected = expected or {200}
        if response.status_code in expected:
            return
        if response.status_code == 404:
            raise HubApplicationError(
                "provider_resource_not_found", "GitHub resource was not found", kind="not_found"
            )
        if response.status_code in {401, 403}:
            raise HubApplicationError(
                "provider_access_denied", "GitHub denied connector access", kind="forbidden"
            )
        if response.status_code == 422:
            raise HubApplicationError(
                "provider_request_invalid", "GitHub rejected the request", kind="invalid"
            )
        raise HubApplicationError(
            "provider_unavailable", "GitHub request could not be completed", kind="upstream_failure"
        )

    @staticmethod
    def _items(data: dict[str, object] | list[object], key: str) -> tuple[dict[str, object], ...]:
        rows = data.get(key) if isinstance(data, dict) else None
        if not isinstance(rows, list) or not all(isinstance(item, dict) for item in rows):
            raise GitHubProviderAdapter._invalid_response()
        return tuple(rows)

    @staticmethod
    def _object(data: dict[str, object] | list[object]) -> dict[str, object]:
        if not isinstance(data, dict):
            raise GitHubProviderAdapter._invalid_response()
        return data

    @staticmethod
    def _invalid_response() -> HubApplicationError:
        return HubApplicationError(
            "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
        )
