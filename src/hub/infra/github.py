"""GitHub REST API adapter for connector-bound source and delivery operations."""

import re
from datetime import datetime
from io import BytesIO
from zipfile import BadZipFile, ZipFile

import httpx

from hub.application.interfaces.delivery import GitHubDeployment, GitHubWorkflow, GitHubWorkflowRun
from hub.application.interfaces.integrations import GitHubProvider, GitHubRepository
from hub.application.shared.errors import HubApplicationError


class GitHubProviderAdapter(GitHubProvider):
    def __init__(self, api_url: str = "https://api.github.com") -> None:
        self.api_url = api_url.rstrip("/")

    async def account(self, access_token: str) -> str:
        data = await self._request(access_token, "GET", "/user")
        login = self._object(data).get("login")
        if not isinstance(login, str) or not login:
            raise HubApplicationError(
                "provider_response_invalid", "GitHub response was invalid", kind="upstream_failure"
            )
        return login

    async def list_repositories(self, access_token: str) -> tuple[GitHubRepository, ...]:
        client, headers = self._client(access_token)
        found: list[GitHubRepository] = []
        async with client:
            for page in range(1, 11):
                response = await client.get(
                    "/user/repos",
                    headers=headers,
                    params={
                        "per_page": 100,
                        "page": page,
                        "affiliation": "owner,collaborator,organization_member",
                        "sort": "full_name",
                    },
                )
                self._check(response)
                data = response.json()
                if not isinstance(data, list):
                    raise self._invalid_response()
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    owner = item.get("full_name")
                    repo_id = item.get("id")
                    url = item.get("html_url")
                    branch = item.get("default_branch")
                    private = item.get("private")
                    if (
                        isinstance(owner, str)
                        and isinstance(repo_id, int)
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
                if len(data) < 100:
                    break
        return tuple(found)

    async def list_workflows(
        self, access_token: str, repository: str
    ) -> tuple[GitHubWorkflow, ...]:
        data = await self._request(
            access_token, "GET", f"/repos/{repository}/actions/workflows", params={"per_page": 100}
        )
        return tuple(self._workflow(row) for row in self._items(data, "workflows"))

    async def list_workflow_runs(
        self, access_token: str, repository: str, workflow_id: str | None
    ) -> tuple[GitHubWorkflowRun, ...]:
        path = (
            f"/repos/{repository}/actions/runs"
            if workflow_id is None
            else (f"/repos/{repository}/actions/workflows/{workflow_id}/runs")
        )
        data = await self._request(access_token, "GET", path, params={"per_page": 100})
        return tuple(self._workflow_run(row) for row in self._items(data, "workflow_runs"))

    async def get_workflow_run(
        self, access_token: str, repository: str, run_id: str
    ) -> GitHubWorkflowRun:
        data = await self._request(
            access_token, "GET", f"/repos/{repository}/actions/runs/{run_id}"
        )
        return self._workflow_run(self._object(data))

    async def get_workflow_logs(
        self, access_token: str, repository: str, run_id: str
    ) -> tuple[tuple[str, str], ...]:
        client, headers = self._client(access_token, follow_redirects=True)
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
        access_token: str,
        repository: str,
        workflow_id: str,
        branch: str,
        inputs: dict[str, str],
    ) -> None:
        await self._request(
            access_token,
            "PUT",
            f"/repos/{repository}/actions/workflows/{workflow_id}/dispatches",
            json={"ref": branch, "inputs": inputs},
            expected={204},
        )

    async def retry_workflow(self, access_token: str, repository: str, run_id: str) -> None:
        await self._request(
            access_token,
            "POST",
            f"/repos/{repository}/actions/runs/{run_id}/rerun",
            expected={201},
        )

    async def cancel_workflow(self, access_token: str, repository: str, run_id: str) -> None:
        await self._request(
            access_token,
            "POST",
            f"/repos/{repository}/actions/runs/{run_id}/cancel",
            expected={202},
        )

    async def list_deployments(
        self, access_token: str, repository: str
    ) -> tuple[GitHubDeployment, ...]:
        data = await self._request(
            access_token, "GET", f"/repos/{repository}/deployments", params={"per_page": 100}
        )
        if not isinstance(data, list):
            raise self._invalid_response()
        rows: list[GitHubDeployment] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            deployment_id = item.get("id")
            if not isinstance(deployment_id, int):
                continue
            statuses = await self._request(
                access_token,
                "GET",
                f"/repos/{repository}/deployments/{deployment_id}/statuses",
                params={"per_page": 1},
            )
            latest = statuses[0] if isinstance(statuses, list) and statuses else {}
            rows.append(self._deployment(item, latest if isinstance(latest, dict) else {}))
        return tuple(rows)

    async def get_deployment(
        self, access_token: str, repository: str, deployment_id: str
    ) -> GitHubDeployment:
        item = self._object(
            await self._request(
                access_token, "GET", f"/repos/{repository}/deployments/{deployment_id}"
            )
        )
        statuses = await self._request(
            access_token,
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
        access_token: str,
        method: str,
        path: str,
        *,
        params: dict[str, str | int | bool] | None = None,
        json: dict[str, object] | None = None,
        expected: set[int] | None = None,
    ) -> dict[str, object] | list[object]:
        client, headers = self._client(access_token)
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

    def _client(
        self, access_token: str, *, follow_redirects: bool = False
    ) -> tuple[httpx.AsyncClient, dict[str, str]]:
        if not access_token:
            raise HubApplicationError(
                "connector_unavailable", "GitHub connector is unavailable", kind="unavailable"
            )
        return httpx.AsyncClient(
            base_url=self.api_url, timeout=20.0, follow_redirects=follow_redirects
        ), {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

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
