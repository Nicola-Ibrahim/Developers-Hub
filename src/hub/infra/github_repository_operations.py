"""RepositoryOperations responsibilities for the GitHub REST provider."""

import base64
import binascii
import json
import re
from urllib.parse import quote
from uuid import UUID

import httpx

from hub.application.interfaces.delivery import GitHubPullRequest
from hub.application.interfaces.integrations import (
    MAX_SOURCE_IMPORT_CONTENT_BYTES,
    GitHubRepository,
    ProviderCredential,
    SourceArchiveContent,
)
from hub.application.shared.errors import HubApplicationError
from hub.infra.github_common import _MAX_GITHUB_LIST_PAGES, _REPOSITORY_PATH
from hub.infra.github_transport import GitHubTransport


class GitHubRepositoryOperations(GitHubTransport):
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
        """Publish generated files on a branch for customer review before merge."""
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
        existing_blobs: dict[str, str] = {}
        for row in entries:
            if not isinstance(row, dict):
                raise self._invalid_response()
            path, blob_sha = row.get("path"), row.get("sha")
            if not isinstance(path, str):
                continue
            if row.get("type") != "blob" or not isinstance(blob_sha, str):
                continue
            if not re.fullmatch(r"[0-9a-f]{40,64}", blob_sha):
                raise self._invalid_response()
            existing_blobs[path] = blob_sha

        publication_files: list[SourceArchiveContent] = []
        for item in files:
            existing_blob_sha = existing_blobs.get(item.path)
            if existing_blob_sha is None:
                publication_files.append(item)
                continue
            existing_content = await self._read_configuration_blob(
                credential, repository, existing_blob_sha
            )
            if existing_content != item.content:
                raise HubApplicationError(
                    "configuration_file_conflict",
                    "Generated configuration conflicts with an existing customer file; "
                    "the file was left unchanged",
                    kind="conflict",
                )
        if not publication_files:
            raise HubApplicationError(
                "configuration_already_present",
                "All generated configuration files already exist with the reviewed content",
                kind="conflict",
            )
        publication = tuple(publication_files)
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
                credential, repository, base_sha, branch_sha, publication, set(existing_blobs)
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
            for item in publication:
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

    async def _read_configuration_blob(
        self, credential: ProviderCredential, repository: str, blob_sha: str
    ) -> bytes:
        data = self._object(
            await self._request(credential, "GET", f"/repos/{repository}/git/blobs/{blob_sha}")
        )
        content, encoding, size = data.get("content"), data.get("encoding"), data.get("size")
        if (
            not isinstance(content, str)
            or encoding != "base64"
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
            or size > 1_000_000
        ):
            raise self._invalid_response()
        compact_content = "".join(content.split())
        if len(compact_content) > 1_333_336:
            raise self._invalid_response()
        try:
            decoded = base64.b64decode(compact_content, validate=True)
        except (ValueError, binascii.Error) as error:
            raise self._invalid_response() from error
        if len(decoded) != size:
            raise self._invalid_response()
        return decoded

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
