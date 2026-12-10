from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import IntegrationRepository, RepositoryDetails
from identity.contracts import AuthenticatedPrincipal
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListRepositoriesQuery(BaseModel, Query[tuple[RepositoryDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="integrations.repositories.list", resource="repository"
    )

    project_id: UUID
    visibility: Literal["all", "assigned"] = "assigned"


@query_handler(ListRepositoriesQuery)
class ListRepositoriesHandler:
    def __init__(
        self, repository: IntegrationRepository, principal: AuthenticatedPrincipal
    ) -> None:
        self.repository, self.principal = repository, principal

    async def execute(self, query: ListRepositoriesQuery) -> tuple[RepositoryDetails, ...]:
        return await self.repository.list_repositories(
            project_id=query.project_id,
            user_id=self.principal.user_id,
            visibility=query.visibility,
        )
