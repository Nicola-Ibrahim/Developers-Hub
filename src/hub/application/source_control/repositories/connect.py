from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.source_control import (
    GitHubProvider,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.application.source_control.repositories.provider_access import get_installation
from hub.domain.errors import DomainError
from hub.domain.source_control.connected_repository import ConnectedRepository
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
        credential = await get_installation(
            self.repository, project_id=command.project_id, connector_id=command.connector_id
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
        integration = await self.repository.get_source_control_connection(
            project_id=provider_result.project_id,
            connector_id=provider_result.connection_id,
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        try:
            provider_result = integration.connect_repository(
                repository_id=provider_result.id,
                provider_repository_id=provider_result.provider_repository_id,
                slug=provider_result.slug.value,
                web_url=provider_result.web_url,
                default_branch=provider_result.default_branch,
            )
        except DomainError as error:
            raise HubApplicationError(
                "connector_disconnected",
                "The GitHub connector is disconnected",
                kind="unavailable",
            ) from error
        existing = await self.repository.get_repository_by_provider_id(
            project_id=provider_result.project_id,
            connector_id=provider_result.connection_id,
            provider_repository_id=provider_result.provider_repository_id,
        )
        if existing is not None:
            if existing.connected:
                raise HubApplicationError(
                    "repository_already_connected",
                    "ConnectedRepository is already connected to this project",
                    kind="conflict",
                )
            provider_result = existing.reconnect(provider_result)
        if not await self.repository.connect_repository(provider_result):
            raise HubApplicationError(
                "repository_already_connected",
                "ConnectedRepository is already connected to this project",
                kind="conflict",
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
