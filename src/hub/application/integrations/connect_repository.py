from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.domain.integrations.integration import Provider
from hub.domain.integrations.repository import Repository, RepositorySlug
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class ConnectRepositoryResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str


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
        credential = await self.repository.get_provider_credential(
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
        await self.repository.connect_repository(provider_result)
        return ConnectRepositoryResult(
            id=provider_result.id,
            project_id=provider_result.project_id,
            connector_id=provider_result.integration_id,
            provider=provider_result.provider.value,
            provider_repository_id=provider_result.provider_repository_id,
            slug=provider_result.slug.value,
            web_url=provider_result.web_url,
            default_branch=provider_result.default_branch,
        )
