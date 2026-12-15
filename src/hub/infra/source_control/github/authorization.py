"""GitHub App installation and interactive user authorization verification."""

from typing import Literal, cast

import httpx

from hub.application.interfaces.source_control import GitHubInstallationAccount
from hub.application.shared.errors import HubApplicationError
from hub.infra.source_control.github.client import GitHubOperations, GitHubTransport


class GitHubAuthorizationOperations(GitHubOperations):
    async def verify_installation(self, installation_id: int) -> GitHubInstallationAccount:
        login, account_type, account_id, suspended = await self._installation_account_details(
            installation_id
        )
        return GitHubInstallationAccount(
            installation_id, account_id, login, suspended, account_type
        )

    async def verify_authorized_installation(
        self, *, code: str, verifier: str, installation_id: int
    ) -> bool:
        """Use a one-time OAuth token to verify the user can access this installation."""
        transport = self._transport
        if (
            not transport._oauth_client_id
            or not transport._oauth_client_secret
            or not transport._oauth_callback_url
        ):
            raise HubApplicationError(
                "github_app_not_configured",
                "GitHub authorization is not configured",
                kind="unavailable",
            )
        async with httpx.AsyncClient(timeout=20.0) as client:
            try:
                response = await client.post(
                    "https://github.com/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={
                        "client_id": transport._oauth_client_id,
                        "client_secret": transport._oauth_client_secret,
                        "code": code,
                        "redirect_uri": transport._oauth_callback_url,
                        "code_verifier": verifier,
                    },
                )
                GitHubTransport._check(response)
                payload = GitHubTransport._object(response.json())
                token = payload.get("access_token")
                if not isinstance(token, str) or not token.startswith("ghu_"):
                    return False
                headers = {
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                }
                user = await client.get(f"{transport.api_url}/user", headers=headers)
                GitHubTransport._check(user)
                user_id = GitHubTransport._object(user.json()).get("id")
                if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
                    return False
                for page in range(1, 21):
                    installations = await client.get(
                        f"{transport.api_url}/user/installations",
                        headers=headers,
                        params={"per_page": 100, "page": page},
                    )
                    GitHubTransport._check(installations)
                    values = GitHubTransport._object(installations.json()).get("installations")
                    if not isinstance(values, list):
                        return False
                    if any(
                        isinstance(item, dict) and item.get("id") == installation_id
                        for item in values
                    ):
                        return True
                    if len(values) < 100:
                        break
                return False
            except httpx.HTTPError as error:
                raise HubApplicationError(
                    "provider_unavailable", "GitHub is unavailable", kind="unavailable"
                ) from error

    async def _installation_account_details(
        self, installation_id: int
    ) -> tuple[str, Literal["User", "Organization"], int, bool]:
        if (
            isinstance(installation_id, bool)
            or not isinstance(installation_id, int)
            or not 1 <= installation_id <= 9_223_372_036_854_775_807
        ):
            raise HubApplicationError(
                "connector_credential_invalid", "GitHub installation is invalid", kind="invalid"
            )
        transport = self._transport
        client = httpx.AsyncClient(base_url=transport.api_url, timeout=20.0)
        try:
            response = await client.get(
                f"/app/installations/{installation_id}",
                headers=transport._app_headers(),
            )
        except httpx.HTTPError as error:
            raise HubApplicationError(
                "provider_unavailable", "GitHub is unavailable", kind="unavailable"
            ) from error
        finally:
            await client.aclose()
        GitHubTransport._check(response)
        installation = GitHubTransport._object(response.json())
        account = installation.get("account")
        if not isinstance(account, dict):
            raise GitHubTransport._invalid_response()
        login = account.get("login")
        account_type = account.get("type")
        account_id = account.get("id")
        suspended = installation.get("suspended_at") is not None
        if (
            not isinstance(login, str)
            or not login
            or account_type not in {"User", "Organization"}
            or isinstance(account_id, bool)
            or not isinstance(account_id, int)
            or account_id < 1
        ):
            raise GitHubTransport._invalid_response()
        return login, cast(Literal["User", "Organization"], account_type), account_id, suspended
