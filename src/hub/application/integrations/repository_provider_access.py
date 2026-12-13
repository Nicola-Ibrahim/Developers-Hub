"""Resolve repository ownership and connector state before provider calls."""

from uuid import UUID

from hub.application.interfaces.integrations import (
    IntegrationRepository,
    ProviderCredential,
    ProviderCredentialError,
    RepositoryProviderAccess,
)
from hub.application.shared.errors import HubApplicationError


async def get_repository_provider_access(
    repository: IntegrationRepository, *, project_id: UUID, repository_id: UUID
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

    connector = await repository.get_provider_integration(
        project_id=project_id, connector_id=connected_repository.integration_id
    )
    if (
        connector is None
        or connector.id != connected_repository.integration_id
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

    credential = await get_provider_credential(
        repository, project_id=project_id, connector_id=connector.id
    )
    if credential is None:
        raise HubApplicationError(
            "connector_credential_unavailable",
            "The GitHub connector credential is unavailable",
            kind="unavailable",
        )
    return RepositoryProviderAccess(connected_repository.slug.value, credential)


async def get_provider_credential(
    repository: IntegrationRepository, *, project_id: UUID, connector_id: UUID
) -> ProviderCredential | None:
    try:
        return await repository.get_provider_credential(
            project_id=project_id, connector_id=connector_id
        )
    except ProviderCredentialError as error:
        raise provider_credential_failure(error) from error


def provider_credential_failure(error: ProviderCredentialError) -> HubApplicationError:
    if error.code == "credential_encryption_unavailable":
        return HubApplicationError(
            error.code,
            "Provider credential encryption is not configured",
            kind="unavailable",
        )
    if error.code == "connector_credential_invalid":
        return HubApplicationError(
            error.code, "The GitHub connector credential is invalid", kind="unavailable"
        )
    return HubApplicationError(
        "connector_credential_unavailable",
        "The GitHub connector credential is unavailable",
        kind="unavailable",
    )
