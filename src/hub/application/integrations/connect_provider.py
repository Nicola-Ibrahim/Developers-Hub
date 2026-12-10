from datetime import datetime
from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, SecretStr

from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    ProviderIntegrationProjection,
)
from hub.application.interfaces.provider_execution import ExternalCall
from hub.domain.integrations.integration import Provider, ProviderIntegration
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class ConnectProviderResult(ProviderIntegrationProjection):
    pass


class ConnectProviderCommand(BaseModel, Command[ConnectProviderResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.provider.connect", resource="repository"
    )

    project_id: UUID
    access_token: SecretStr
    now: datetime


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
    ) -> ExternalCall[ProviderIntegration]:
        token = command.access_token.get_secret_value()
        project_id = command.project_id
        connected_by = self.principal.user_id
        integration_id = uuid4()
        github = self.github

        async def invoke() -> ProviderIntegration:
            account = await github.account(token)
            return ProviderIntegration(
                integration_id, project_id, Provider.GITHUB, account, connected_by
            )

        return ExternalCall(invoke)

    async def persist_external(
        self, command: ConnectProviderCommand, provider_result: ProviderIntegration
    ) -> ConnectProviderResult:
        result = await self.repository.connect_provider(
            integration=provider_result,
            access_token=command.access_token.get_secret_value(),
            now=command.now,
        )
        return ConnectProviderResult.model_validate(result.model_dump())
