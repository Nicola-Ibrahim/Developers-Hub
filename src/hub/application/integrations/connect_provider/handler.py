from uuid import uuid4

from hub.application.integrations.connect_provider.command import ConnectProviderCommand
from hub.application.interfaces.integrations import (
    ConnectorDetails,
    GitHubProvider,
    IntegrationRepository,
)
from hub.domain.integrations.connector import Connector
from hub.domain.integrations.provider import Provider
from shared.mediator import command_handler


@command_handler(ConnectProviderCommand)
class ConnectProviderHandler:
    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def execute(self, command: ConnectProviderCommand) -> ConnectorDetails:
        assert command.project_id is not None
        assert command.actor_id is not None
        token = command.access_token.get_secret_value()
        account = await self.github.account(token)
        connector = Connector(
            uuid4(), command.project_id, Provider.GITHUB, account, command.actor_id
        )
        return await self.repository.connect_provider(
            connector=connector, access_token=token, now=command.now
        )
