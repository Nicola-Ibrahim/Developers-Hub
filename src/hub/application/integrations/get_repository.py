from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository, RepositoryProjection
from hub.application.shared.errors import HubApplicationError
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetRepositoryResult(RepositoryProjection):
    pass


class GetRepositoryQuery(BaseModel, Query[GetRepositoryResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repositories.get", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@query_handler(GetRepositoryQuery)
class GetRepositoryHandler:
    def __init__(self, repository: IntegrationRepository) -> None:
        self.repository = repository

    async def execute(self, query: GetRepositoryQuery) -> GetRepositoryResult:
        repository = await self.repository.get_repository(
            project_id=query.project_id,
            repository_id=query.repository_id,
        )
        if repository is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        return GetRepositoryResult.model_validate(repository.model_dump())
