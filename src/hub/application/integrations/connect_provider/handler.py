from typing import ClassVar
from uuid import uuid4

from hub.application.integrations.connect_provider.command import ConnectProviderCommand
from hub.application.interfaces.integrations import (
    ConnectorDetails,
    GitHubProvider,
    IntegrationRepository,
)
from hub.domain.integrations.connector import Connector
from hub.domain.integrations.provider import Provider
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import command_handler


@command_handler(ConnectProviderCommand)
class ConnectProviderHandler:
    external_provider_operation: ClassVar[bool] = True
    persists_provider_result: ClassVar[bool] = True

    def __init__(
        self,
        repository: IntegrationRepository,
        github: GitHubProvider,
        principal: AuthenticatedPrincipal,
    ) -> None:
        self.repository, self.github, self.principal = repository, github, principal

    async def execute(self, command: ConnectProviderCommand) -> ConnectorDetails:
        await self.prepare_external(command)
        connector = await self.execute_external(command, None)
        return await self.persist_external(command, connector)

    async def prepare_external(self, command: ConnectProviderCommand) -> None:
        assert command.project_id is not None
        return None

    async def execute_external(
        self, command: ConnectProviderCommand, _prepared: object
    ) -> Connector:
        assert command.project_id is not None
        token = command.access_token.get_secret_value()
        account = await self.github.account(token)
        return Connector(
            uuid4(), command.project_id, Provider.GITHUB, account, self.principal.user_id
        )

    async def persist_external(
        self, command: ConnectProviderCommand, provider_result: object
    ) -> ConnectorDetails:
        assert command.project_id is not None
        if not isinstance(provider_result, Connector):
            raise TypeError("Provider connection requires a verified connector account.")
        return await self.repository.connect_provider(
            connector=provider_result,
            access_token=command.access_token.get_secret_value(),
            now=command.now,
        )
