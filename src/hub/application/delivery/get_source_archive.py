"""Retrieve bounded source bytes for one immutable, authorized repository revision."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.integrations.repository_provider_access import get_repository_provider_access
from hub.application.interfaces.integrations import GitHubProvider, IntegrationRepository
from hub.application.shared.external_execution import ExternalCall
from hub.domain.delivery.source_revision import SourceRevision
from shared.mediator import AuthorizationMetadata, Query, external_query_handler


class GetSourceArchiveResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    commit_sha: str
    content: bytes = Field(repr=False)


class GetSourceArchiveQuery(BaseModel, Query[GetSourceArchiveResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="delivery.source_archives.get", resource="repository"
    )

    project_id: UUID
    repository_id: UUID
    commit_sha: str = Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


@external_query_handler(GetSourceArchiveQuery)
class GetSourceArchiveHandler:
    def __init__(self, integrations: IntegrationRepository, github: GitHubProvider) -> None:
        self.integrations = integrations
        self.github = github

    async def prepare_external(
        self, query: GetSourceArchiveQuery
    ) -> ExternalCall[GetSourceArchiveResult]:
        revision = SourceRevision(query.commit_sha)
        access = await get_repository_provider_access(
            self.integrations, project_id=query.project_id, repository_id=query.repository_id
        )
        github = self.github

        async def invoke() -> GetSourceArchiveResult:
            archive = await github.get_source_archive(access.credential, access.slug, revision)
            return GetSourceArchiveResult(
                commit_sha=archive.source_revision.commit_sha,
                content=archive.content,
            )

        return ExternalCall(invoke)
