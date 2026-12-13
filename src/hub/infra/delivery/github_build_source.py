"""Read connector-scoped source in a short database phase, then call GitHub."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.integrations.repository_provider_access import get_repository_provider_access
from hub.application.interfaces.delivery import (
    BuildSourceFailure,
    BuildSourceProvider,
    GitHubSourceArchive,
)
from hub.application.interfaces.integrations import (
    GitHubProvider,
    ProviderCredentialCipher,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.delivery.build import Build
from hub.infra.persistence.repositories.integrations import SQLAlchemyIntegrationRepository

_NON_RETRYABLE_SOURCE_ERRORS = {
    "repository_not_found",
    "repository_disconnected",
    "connector_disconnected",
    "connector_credential_invalid",
    "connector_credential_unavailable",
}


class GitHubBuildSourceProvider(BuildSourceProvider):
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cipher: ProviderCredentialCipher | None,
        github: GitHubProvider,
    ) -> None:
        self._sessions = sessions
        self._cipher = cipher
        self._github = github

    async def source_archive(self, build: Build) -> GitHubSourceArchive:
        try:
            async with self._sessions() as session, session.begin():
                repository = SQLAlchemyIntegrationRepository(session, self._cipher)
                access = await get_repository_provider_access(
                    repository,
                    project_id=build.project_id,
                    repository_id=build.repository_id,
                )
        except HubApplicationError as error:
            raise BuildSourceFailure(
                "source_access_unavailable",
                retryable=error.code not in _NON_RETRYABLE_SOURCE_ERRORS,
            ) from error

        try:
            archive = await self._github.get_source_archive(
                access.credential,
                access.slug,
                build.source_revision,
            )
        except HubApplicationError as error:
            raise BuildSourceFailure(
                "source_provider_unavailable",
                retryable=error.kind in {"unavailable", "upstream_failure"},
            ) from error
        if archive.source_revision != build.source_revision:
            raise BuildSourceFailure("source_revision_mismatch", retryable=False)
        return archive
