from datetime import datetime
from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from hub.application.integrations.repository_provider_access import provider_credential_failure
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    ProviderCredential,
    ProviderCredentialError,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.domain.integrations.integration import Provider, ProviderIntegration
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class ConnectProviderResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime
    connected: bool = True


class ConnectProviderCommand(BaseModel, Command[ConnectProviderResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.provider.connect", resource="repository"
    )

    project_id: UUID
    access_token: SecretStr | None = None
    installation_id: int | None = Field(
        default=None, gt=0, le=9_223_372_036_854_775_807, strict=True
    )
    now: datetime

    @model_validator(mode="after")
    def require_one_credential_mode(self) -> "ConnectProviderCommand":
        try:
            ProviderCredential(
                access_token=(
                    self.access_token.get_secret_value() if self.access_token is not None else None
                ),
                installation_id=self.installation_id,
            )
        except ValueError as error:
            raise ValueError("Exactly one valid provider credential mode is required.") from error
        return self


@external_command_handler(ConnectProviderCommand, persists_result=True)
class ConnectProviderHandler:
    def __init__(
        self,
        repository: IntegrationRepository,
        github: GitHubProvider,
        principal: AuthenticatedPrincipal,
    ) -> None:
        self.repository, self.github, self.principal = repository, github, principal

    async def prepare_external(
        self, command: ConnectProviderCommand
    ) -> ExternalCall[tuple[ProviderIntegration, ProviderCredential]]:
        credential = ProviderCredential(
            access_token=(
                command.access_token.get_secret_value()
                if command.access_token is not None
                else None
            ),
            installation_id=command.installation_id,
        )
        project_id = command.project_id
        connected_by = self.principal.user_id
        integration_id = uuid4()
        github = self.github

        async def invoke() -> tuple[ProviderIntegration, ProviderCredential]:
            if credential.installation_id is not None:
                account = await github.installation_account(credential.installation_id)
            else:
                account = await github.account(credential)
            integration = ProviderIntegration(
                integration_id, project_id, Provider.GITHUB, account, connected_by
            )
            return integration, credential

        return ExternalCall(invoke)

    async def persist_external(
        self,
        command: ConnectProviderCommand,
        provider_result: tuple[ProviderIntegration, ProviderCredential],
    ) -> ConnectProviderResult:
        integration, credential = provider_result
        existing = await self.repository.get_provider_integration_by_account(
            project_id=integration.project_id,
            provider=integration.provider.value,
            external_account_id=integration.external_account_id,
        )
        if existing is not None:
            if existing.connected:
                raise HubApplicationError(
                    "connector_conflict",
                    "This GitHub account is already connected",
                    kind="conflict",
                )
            integration = existing.reconnect(connected_by=self.principal.user_id)
        try:
            persisted = await self.repository.connect_provider(
                integration=integration,
                credential=credential,
                now=command.now,
            )
        except ProviderCredentialError as error:
            raise provider_credential_failure(error) from error
        if not persisted:
            raise HubApplicationError(
                "connector_conflict",
                "This GitHub account is already connected",
                kind="conflict",
            )
        return ConnectProviderResult(
            id=integration.id,
            project_id=integration.project_id,
            provider=integration.provider.value,
            account=integration.external_account_id,
            connected_by=integration.connected_by,
            connected_at=command.now,
            connected=True,
        )
