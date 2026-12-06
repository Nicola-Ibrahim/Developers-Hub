from uuid import uuid4

from hub.application.integrations.connect_provider.command import ConnectProvider
from hub.application.interfaces.integrations import (
    ConnectorDetails,
    GitHubProvider,
    IntegrationRepository,
)
from hub.domain.integrations.connector import Connector
from hub.domain.integrations.provider import Provider
from shared.mediator import CommandHandler


class ConnectProviderHandler(CommandHandler[ConnectProvider]):
    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def execute(self, command: ConnectProvider) -> ConnectorDetails:
        token = command.access_token.get_secret_value()
        account = await self.github.account(token)
        connector = Connector(
            uuid4(), command.access.project_id, Provider.GITHUB, account, command.access.user_id
        )
        return await self.repository.connect_provider(
            connector=connector, access_token=token, now=command.now
        )
