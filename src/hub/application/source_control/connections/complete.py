"""Verify GitHub's setup and OAuth callbacks before persisting an installation."""

import base64
import hashlib
import hmac
from dataclasses import replace
from datetime import UTC, datetime
from typing import ClassVar
from urllib.parse import urlencode
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.source_control import (
    GitHubAuthorizationSettings,
    GitHubConnectionAttempt,
    GitHubProvider,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.domain.source_control.connection import SourceControlConnection, SourceControlProvider
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class CompleteGitHubConnectionResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_url: str | None = None
    project_id: UUID
    connected: bool = False
    rejected: bool = False


class CompleteGitHubConnectionCommand(BaseModel, Command[CompleteGitHubConnectionResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.connection.connect", resource="source_control"
    )
    project_id: UUID
    state: str
    installation_id: int | None = None
    code: str | None = None
    verifier: str | None = None
    rejected: bool = False
    now: datetime


@external_command_handler(CompleteGitHubConnectionCommand, persists_result=True)
class CompleteGitHubConnectionHandler:
    def __init__(
        self,
        repository: SourceControlRepository,
        github: GitHubProvider,
        principal: AuthenticatedPrincipal,
        settings: GitHubAuthorizationSettings,
    ) -> None:
        self._repository, self._github = repository, github
        self._principal, self._settings = principal, settings

    async def prepare_external(
        self, command: CompleteGitHubConnectionCommand
    ) -> ExternalCall[object]:
        attempt = await self._load_attempt(command)
        if command.rejected:
            if attempt.status not in {"install", "authorize"}:
                raise self._invalid_state()
            await self._repository.update_connection_attempt(replace(attempt, status="rejected"))

            async def rejected() -> object:
                return None

            return ExternalCall(rejected)
        if command.installation_id is not None:
            if attempt.status != "install":
                raise self._invalid_state()
            await self._repository.update_connection_attempt(
                replace(attempt, status="verifying_installation")
            )

            async def inspect_installation() -> object:
                account = await self._github.verify_installation(command.installation_id or 0)
                if account.suspended:
                    raise HubApplicationError(
                        "installation_suspended",
                        "GitHub App installation is suspended",
                        kind="unavailable",
                    )
                return account

            return ExternalCall(inspect_installation)
        if command.code is None or command.verifier is None or attempt.status != "authorize":
            raise self._invalid_state()
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(command.verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        if not hmac.compare_digest(challenge, attempt.pkce_challenge):
            raise self._invalid_state()
        if attempt.installation_id is None:
            raise self._invalid_state()
        await self._repository.update_connection_attempt(replace(attempt, status="verifying_user"))

        async def verify_user() -> object:
            return await self._github.verify_authorized_installation(
                code=command.code or "",
                verifier=command.verifier or "",
                installation_id=attempt.installation_id or 0,
            )

        return ExternalCall(verify_user)

    async def persist_external(
        self, command: CompleteGitHubConnectionCommand, provider_result: object
    ) -> CompleteGitHubConnectionResult:
        attempt = await self._load_attempt(command)
        if attempt.status == "rejected":
            await self._repository.complete_connection_attempt(attempt.state_digest)
            return CompleteGitHubConnectionResult(project_id=attempt.project_id, rejected=True)
        if command.installation_id is not None:
            if attempt.status != "verifying_installation":
                raise self._invalid_state()
            account = provider_result
            account_id = getattr(account, "account_id", None)
            login = getattr(account, "login", None)
            if not isinstance(account_id, int) or not isinstance(login, str):
                raise self._invalid_state()
            await self._repository.update_connection_attempt(
                replace(
                    attempt,
                    status="authorize",
                    installation_id=command.installation_id,
                    account_id=account_id,
                    account_login=login,
                )
            )
            query = urlencode(
                {
                    "client_id": self._settings.github_client_id,
                    "redirect_uri": self._settings.github_callback_url,
                    "state": command.state,
                    "code_challenge": attempt.pkce_challenge,
                    "code_challenge_method": "S256",
                }
            )
            return CompleteGitHubConnectionResult(
                authorization_url=f"https://github.com/login/oauth/authorize?{query}",
                project_id=command.project_id,
            )
        if attempt.status != "verifying_user":
            raise self._invalid_state()
        if (
            provider_result is not True
            or attempt.installation_id is None
            or attempt.account_id is None
            or attempt.account_login is None
        ):
            await self._repository.complete_connection_attempt(attempt.state_digest)
            raise HubApplicationError(
                "github_installation_not_authorized",
                "The GitHub user cannot access this installation",
                kind="forbidden",
            )
        integration = SourceControlConnection(
            id=uuid4(),
            project_id=attempt.project_id,
            provider=SourceControlProvider.GITHUB,
            account_login=attempt.account_login,
            connected_by=attempt.user_id,
            installation_id=attempt.installation_id,
            account_id=attempt.account_id,
        )
        existing = await self._repository.get_connection_by_account(
            project_id=attempt.project_id,
            provider=SourceControlProvider.GITHUB.value,
            account_id=attempt.account_id,
            account_login=attempt.account_login,
        )
        if existing is not None:
            if existing.connected:
                raise HubApplicationError(
                    "connector_conflict",
                    "This GitHub account is already connected",
                    kind="conflict",
                )
            integration = existing.reconnect(
                connected_by=attempt.user_id,
                installation_id=attempt.installation_id,
                account_id=attempt.account_id,
                account_login=attempt.account_login,
            )
        if not await self._repository.connect_source_control(
            integration=integration, now=command.now
        ):
            raise HubApplicationError(
                "connector_conflict",
                "This GitHub installation is already connected",
                kind="conflict",
            )
        await self._repository.complete_connection_attempt(attempt.state_digest)
        return CompleteGitHubConnectionResult(project_id=attempt.project_id, connected=True)

    async def _load_attempt(
        self, command: CompleteGitHubConnectionCommand
    ) -> GitHubConnectionAttempt:
        digest = hashlib.sha256(command.state.encode()).hexdigest()
        attempt = await self._repository.get_connection_attempt(digest)
        if (
            attempt is None
            or attempt.expires_at <= command.now.astimezone(UTC)
            or attempt.project_id != command.project_id
            or attempt.user_id != self._principal.user_id
            or attempt.session_id != self._principal.session_id
        ):
            raise self._invalid_state()
        return attempt

    @staticmethod
    def _invalid_state() -> HubApplicationError:
        return HubApplicationError(
            "github_authorization_state_invalid",
            "GitHub authorization expired or is invalid",
            kind="invalid",
        )
