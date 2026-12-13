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
from zipfile import BadZipFile, ZipFile

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from hub.application.interfaces.delivery import (
    GitHubBranch,
    GitHubCommit,
    GitHubDeployment,
    GitHubPullRequest,
    GitHubSourceArchive,
    GitHubWorkflow,
    GitHubWorkflowRun,
)
from hub.application.interfaces.integrations import (
    GitHubProvider,
    GitHubRepository,
    ProviderCredential,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.delivery.source_revision import SourceRevision

_REPOSITORY_PATH = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")
_MAX_ARCHIVE_BYTES = 50_000_000
_MAX_ARCHIVE_FILES = 20_000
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
        if not isinstance(login, str) or not login:
            raise self._invalid_response()
        return login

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
                    if (
                        isinstance(owner, str)
                        and isinstance(repo_id, int)
                        and not isinstance(repo_id, bool)
                        and repo_id > 0
                        and isinstance(url, str)
                        and isinstance(branch, str)
                        and isinstance(private, bool)
                    ):
                        found.append(
                            GitHubRepository(
                                provider_repository_id=str(repo_id),
                                slug=owner.casefold(),
                                web_url=url,
                                default_branch=branch,
                                private=private,
                            )
                        )
                    else:
                        raise self._invalid_response()
                if len(repositories) < 100:
                    break
            else:
                raise self._list_too_large()
        return tuple(found)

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
                                if int(content_length) > _MAX_ARCHIVE_BYTES:
                                    raise self._archive_too_large()
                            except ValueError as error:
                                raise self._invalid_response() from error
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > _MAX_ARCHIVE_BYTES:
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
        if not content or len(content) > _MAX_ARCHIVE_BYTES:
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
        return GitHubWorkflowRun(
            id=cls._identifier(row.get("id")),
            workflow_id=cls._identifier(row.get("workflow_id")),
            workflow_name=cls._string(row.get("name")),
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
