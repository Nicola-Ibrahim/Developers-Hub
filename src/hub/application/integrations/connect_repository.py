from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    RepositoryProjection,
)
from hub.application.interfaces.provider_execution import ExternalCall
from hub.application.shared.errors import HubApplicationError
from hub.domain.integrations.integration import Provider
from hub.domain.integrations.repository import Repository, RepositorySlug
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class ConnectRepositoryResult(RepositoryProjection):
    pass


class ConnectRepositoryCommand(BaseModel, Command[ConnectRepositoryResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repositories.connect", resource="repository"
    )

    project_id: UUID
    connector_id: UUID
    provider_repository_id: str


@external_command_handler(ConnectRepositoryCommand, persists_result=True)
class ConnectRepositoryHandler:
    def __init__(self, repository: IntegrationRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def prepare_external(self, command: ConnectRepositoryCommand) -> ExternalCall[Repository]:
        credential = await self.repository.get_provider_integration_credential(
            project_id=command.project_id, connector_id=command.connector_id
        )
        provider_id = command.provider_repository_id
        project_id = command.project_id
        connector_id = command.connector_id
        github = self.github

        async def invoke() -> Repository:
            available = await github.list_repositories(credential.access_token)
            selected = next(
                (item for item in available if item.provider_repository_id == provider_id),
                None,
            )
            if selected is None:
                raise HubApplicationError(
                    "provider_repository_not_found",
                    "GitHub repository was not found",
                    kind="not_found",
                )
            return Repository(
                uuid4(),
                project_id,
                connector_id,
                Provider.GITHUB,
                selected.provider_repository_id,
                RepositorySlug(selected.slug),
                selected.web_url,
                selected.default_branch,
            )

        return ExternalCall(invoke)

    async def persist_external(
        self, command: ConnectRepositoryCommand, provider_result: Repository
    ) -> ConnectRepositoryResult:
        result = await self.repository.connect_repository(provider_result)
        return ConnectRepositoryResult.model_validate(result.model_dump())
