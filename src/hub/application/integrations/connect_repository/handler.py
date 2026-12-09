from typing import ClassVar
from uuid import uuid4

from hub.application.integrations.connect_repository.command import ConnectRepositoryCommand
from hub.application.interfaces.integrations import (
    ConnectorCredential,
    GitHubProvider,
    IntegrationRepository,
    RepositoryDetails,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.integrations.connected_repository import ConnectedRepository
from hub.domain.integrations.provider import Provider
from hub.domain.integrations.repository_slug import RepositorySlug
from shared.mediator import command_handler


@command_handler(ConnectRepositoryCommand)
class ConnectRepositoryHandler:
    external_provider_operation: ClassVar[bool] = True
    persists_provider_result: ClassVar[bool] = True

    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def execute(self, command: ConnectRepositoryCommand) -> RepositoryDetails:
        credential = await self.prepare_external(command)
        repository = await self.execute_external(command, credential)
        return await self.persist_external(command, repository)

    async def prepare_external(self, command: ConnectRepositoryCommand) -> ConnectorCredential:
        assert command.project_id is not None
        credential = await self.repository.get_connector_credential(
            project_id=command.project_id, connector_id=command.connector_id
        )
        return credential

    async def execute_external(
        self, command: ConnectRepositoryCommand, prepared: object
    ) -> ConnectedRepository:
        assert command.project_id is not None
        if not isinstance(prepared, ConnectorCredential):
            raise TypeError("Repository connection requires connector credentials.")
        available = await self.github.list_repositories(prepared.access_token)
        selected = next(
            (
                item
                for item in available
                if item.provider_repository_id == command.provider_repository_id
            ),
            None,
        )
        if selected is None:
            raise PlatformRequestError(
                "provider_repository_not_found", "GitHub repository was not found", 404
            )
        return ConnectedRepository(
            uuid4(),
            command.project_id,
            command.connector_id,
            Provider.GITHUB,
            selected.provider_repository_id,
            RepositorySlug(selected.slug),
            selected.web_url,
            selected.default_branch,
        )

    async def persist_external(
        self, command: ConnectRepositoryCommand, provider_result: object
    ) -> RepositoryDetails:
        if not isinstance(provider_result, ConnectedRepository):
            raise TypeError("Repository connection requires a validated repository.")
        return await self.repository.connect_repository(provider_result)
