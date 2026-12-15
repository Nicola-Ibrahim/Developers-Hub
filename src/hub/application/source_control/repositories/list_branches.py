"""List branches and immutable heads for an authorized connected repository."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.source_control import GitHubProvider, SourceControlRepository
from hub.application.shared.external_execution import ExternalCall
from hub.application.source_control.repositories.provider_access import (
    get_repository_provider_access,
)
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class BranchResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: str
    commit_sha: str


class ListBranchesResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[BranchResult, ...]


class ListBranchesQuery(BaseModel, Query[ListBranchesResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.branches.list", resource="repository"
    )

    project_id: UUID
    repository_id: UUID


@external_query_handler(ListBranchesQuery)
class ListBranchesHandler:
    def __init__(self, integrations: SourceControlRepository, github: GitHubProvider) -> None:
        self.integrations, self.github = integrations, github

    async def prepare_external(self, query: ListBranchesQuery) -> ExternalCall[ListBranchesResult]:
        access = await get_repository_provider_access(
            self.integrations, project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> ListBranchesResult:
            branches = await github.list_branches(access.installation, access.slug)
            return ListBranchesResult(
                items=tuple(
                    BranchResult(name=branch.name, commit_sha=branch.commit_sha)
                    for branch in branches
                )
            )

        return ExternalCall(invoke)
