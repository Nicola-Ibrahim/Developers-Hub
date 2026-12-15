"""Resolve repository ownership and connector state before provider calls."""

from uuid import UUID

from hub.application.interfaces.source_control import (
    GitHubInstallation,
    RepositoryProviderAccess,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError


async def get_repository_provider_access(
    repository: SourceControlRepository, *, project_id: UUID, repository_id: UUID
) -> RepositoryProviderAccess:
    connected_repository = await repository.get_repository_state(
        project_id=project_id, repository_id=repository_id
    )
    if (
        connected_repository is None
        or connected_repository.id != repository_id
        or connected_repository.project_id != project_id
    ):
        raise HubApplicationError(
            "repository_not_found", "Connected repository was not found", kind="not_found"
        )
    if not connected_repository.connected:
        raise HubApplicationError(
            "repository_disconnected",
            "The connected repository is disconnected",
            kind="unavailable",
        )

    connector = await repository.get_source_control_connection(
        project_id=project_id, connector_id=connected_repository.connection_id
    )
    if (
        connector is None
        or connector.id != connected_repository.connection_id
        or connector.project_id != project_id
    ):
        raise HubApplicationError(
            "connector_not_found", "GitHub connector was not found", kind="not_found"
        )
    if not connector.connected:
        raise HubApplicationError(
            "connector_disconnected",
            "The GitHub connector is disconnected",
            kind="unavailable",
        )

    installation = await get_installation(
        repository, project_id=project_id, connector_id=connector.id
    )
    if installation is None:
        raise HubApplicationError(
            "connector_credential_unavailable",
            "The GitHub connector credential is unavailable",
            kind="unavailable",
        )
    return RepositoryProviderAccess(connected_repository.slug.value, installation)


async def get_installation(
    repository: SourceControlRepository, *, project_id: UUID, connector_id: UUID
) -> GitHubInstallation | None:
    return await repository.get_installation(project_id=project_id, connector_id=connector_id)
