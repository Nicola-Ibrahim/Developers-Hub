from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.source_control import (
    GitHubInstallation,
    GitHubProvider,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.domain.errors import DomainError
from hub.domain.source_control.repository import ConnectedRepository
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
    connected: bool = True


class ConnectRepositoryCommand(BaseModel, Command[ConnectRepositoryResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.repositories.connect", resource="repository"
    )

    project_id: UUID
    connector_id: UUID
    provider_repository_id: str


async def associate_repository(
    repository: SourceControlRepository,
    candidate: ConnectedRepository,
    *,
    allow_existing: bool,
    conflict_message: str,
) -> ConnectedRepository:
    """Revalidate the connector and atomically associate a provider repository."""
    if candidate.project_id is None or candidate.connection_id is None:
        raise HubApplicationError(
            "provider_repository_mismatch",
            "GitHub returned a repository outside the requested scope",
            kind="conflict",
        )
    connection = await repository.get_source_control_connection(
        project_id=candidate.project_id,
        connector_id=candidate.connection_id,
        for_update=True,
    )
    if connection is None:
        raise HubApplicationError(
            "connector_not_found", "GitHub connector was not found", kind="not_found"
        )
    if not connection.connected:
        raise HubApplicationError(
            "connector_disconnected",
            "The GitHub connector was disconnected before repository association",
            kind="unavailable",
        )
    try:
        associated = connection.connect_repository(
            repository_id=candidate.id,
            provider_repository_id=candidate.provider_repository_id,
            slug=candidate.slug.value,
            web_url=candidate.web_url,
            default_branch=candidate.default_branch,
        )
    except DomainError as error:
        raise HubApplicationError(
            "connector_disconnected",
            "The GitHub connector was disconnected before repository association",
            kind="unavailable",
        ) from error

    existing = await repository.get_repository_by_provider_id(
        project_id=candidate.project_id,
        connector_id=candidate.connection_id,
        provider_repository_id=candidate.provider_repository_id,
    )
    if existing is not None:
        if existing.connected:
            if allow_existing:
                return existing
            raise HubApplicationError(
                "repository_already_connected", conflict_message, kind="conflict"
            )
        associated = existing.reconnect(associated)
    if await repository.connect_repository(associated):
        return associated
    raced = await repository.get_repository_by_provider_id(
        project_id=candidate.project_id,
        connector_id=candidate.connection_id,
        provider_repository_id=candidate.provider_repository_id,
    )
    if allow_existing and raced is not None and raced.connected:
        return raced
    raise HubApplicationError("repository_already_connected", conflict_message, kind="conflict")


@external_command_handler(ConnectRepositoryCommand, persists_result=True)
class ConnectRepositoryHandler:
    def __init__(self, repository: SourceControlRepository, github: GitHubProvider) -> None:
        self.repository, self.github = repository, github

    async def prepare_external(
        self, command: ConnectRepositoryCommand
    ) -> ExternalCall[ConnectedRepository]:
        integration = await self.repository.get_source_control_connection(
            project_id=command.project_id, connector_id=command.connector_id
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        if not integration.connected:
            raise HubApplicationError(
                "connector_disconnected",
                "The GitHub connector is disconnected",
                kind="unavailable",
            )
        if integration.github_user_login is None:
            raise HubApplicationError(
                "connector_user_identity_unavailable",
                "Reconnect GitHub to verify the authorizing user's repository access",
                kind="unavailable",
            )

        github_user_login = integration.github_user_login
        credential = (
            GitHubInstallation(integration.installation_id)
            if integration.installation_id is not None
            else None
        )
        if credential is None:
            raise HubApplicationError(
                "connector_credential_unavailable",
                "The GitHub connector credential is unavailable",
                kind="unavailable",
            )
        provider_id = command.provider_repository_id
        github = self.github

        async def invoke() -> ConnectedRepository:
            available = await github.list_repositories(credential)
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
            if not await github.has_repository_write_access(
                credential, selected.slug, github_user_login
            ):
                raise HubApplicationError(
                    "github_repository_access_denied",
                    "The GitHub user who authorized this connection cannot "
                    "write to this repository",
                    kind="forbidden",
                )
            return integration.connect_repository(
                repository_id=uuid4(),
                provider_repository_id=selected.provider_repository_id,
                slug=selected.slug,
                web_url=selected.web_url,
                default_branch=selected.default_branch,
            )

        return ExternalCall(invoke)

    async def persist_external(
        self, command: ConnectRepositoryCommand, provider_result: ConnectedRepository
    ) -> ConnectRepositoryResult:
        if (
            provider_result.project_id != command.project_id
            or provider_result.connection_id != command.connector_id
            or provider_result.provider_repository_id != command.provider_repository_id
        ):
            raise HubApplicationError(
                "provider_repository_mismatch",
                "SourceControlProvider repository result does not match the requested scope",
                kind="conflict",
            )
        provider_result = await associate_repository(
            self.repository,
            provider_result,
            allow_existing=False,
            conflict_message="ConnectedRepository is already connected to this project",
        )
        return ConnectRepositoryResult(
            id=provider_result.id,
            project_id=provider_result.project_id,
            connector_id=provider_result.connection_id,
            provider=provider_result.provider.value,
            provider_repository_id=provider_result.provider_repository_id,
            slug=provider_result.slug.value,
            web_url=provider_result.web_url,
            default_branch=provider_result.default_branch,
            connected=provider_result.connected,
        )
