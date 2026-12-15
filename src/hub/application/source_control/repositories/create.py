"""Create and connect a private repository owned by the connector's GitHub account."""

from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.source_control import GitHubProvider, SourceControlRepository
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.application.source_control.repositories.provider_access import get_installation
from hub.domain.source_control.connected_repository import ConnectedRepository
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class CreatePrivateRepositoryResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    project_id: UUID
    connector_id: UUID
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    connected: bool = True


class CreatePrivateRepositoryCommand(BaseModel, Command[CreatePrivateRepositoryResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.repositories.create", resource="source_control"
    )

    project_id: UUID
    connector_id: UUID
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    description: str | None = Field(default=None, max_length=350)


@external_command_handler(CreatePrivateRepositoryCommand, persists_result=True)
class CreatePrivateRepositoryHandler:
    def __init__(self, repository: SourceControlRepository, github: GitHubProvider) -> None:
        self._repository = repository
        self._github = github

    async def prepare_external(
        self, command: CreatePrivateRepositoryCommand
    ) -> ExternalCall[ConnectedRepository]:
        integration = await self._repository.get_source_control_connection(
            project_id=command.project_id, connector_id=command.connector_id
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        if not integration.connected:
            raise HubApplicationError(
                "connector_disconnected", "The GitHub connector is disconnected", kind="unavailable"
            )
        credential = await get_installation(
            self._repository,
            project_id=command.project_id,
            connector_id=command.connector_id,
        )
        if credential is None:
            raise HubApplicationError(
                "connector_credential_unavailable",
                "The GitHub connector credential is unavailable",
                kind="unavailable",
            )
        github = self._github

        async def invoke() -> ConnectedRepository:
            expected_slug = f"{integration.account_login}/{command.name}".casefold()
            repositories = await github.list_repositories(credential)
            created = next(
                (item for item in repositories if item.slug.casefold() == expected_slug),
                None,
            )
            if created is not None and not created.private:
                raise HubApplicationError(
                    "repository_name_conflict",
                    "A public repository already uses this name. "
                    "Hub will not change its visibility.",
                    kind="conflict",
                )
            if created is None:
                try:
                    created = await github.create_private_repository(
                        credential,
                        integration.account_login,
                        command.name,
                        command.description,
                    )
                except HubApplicationError as error:
                    # The API outcome can be ambiguous if GitHub accepts the write but
                    # the response is lost. Read the exact account/name to recover it.
                    if error.code not in {"provider_unavailable", "provider_request_invalid"}:
                        raise
                    repositories = await github.list_repositories(credential)
                    created = next(
                        (item for item in repositories if item.slug.casefold() == expected_slug),
                        None,
                    )
                    if created is None:
                        raise
            if created.slug.casefold() != expected_slug or not created.private:
                raise HubApplicationError(
                    "provider_repository_mismatch",
                    "GitHub repository does not match the authorized account and private target",
                    kind="conflict",
                )
            return integration.connect_repository(
                repository_id=uuid4(),
                provider_repository_id=created.provider_repository_id,
                slug=created.slug,
                web_url=created.web_url,
                default_branch=created.default_branch,
            )

        return ExternalCall(invoke)

    async def persist_external(
        self, command: CreatePrivateRepositoryCommand, created: ConnectedRepository
    ) -> CreatePrivateRepositoryResult:
        if (
            created.project_id != command.project_id
            or created.connection_id != command.connector_id
        ):
            raise HubApplicationError(
                "provider_repository_mismatch",
                "GitHub returned a repository outside the requested scope",
                kind="conflict",
            )
        integration = await self._repository.get_source_control_connection(
            project_id=command.project_id, connector_id=command.connector_id
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        if not integration.connected:
            raise HubApplicationError(
                "connector_disconnected",
                "The GitHub connector was disconnected during repository creation",
                kind="unavailable",
            )
        created = integration.connect_repository(
            repository_id=created.id,
            provider_repository_id=created.provider_repository_id,
            slug=created.slug.value,
            web_url=created.web_url,
            default_branch=created.default_branch,
        )
        existing = await self._repository.get_repository_by_provider_id(
            project_id=command.project_id,
            connector_id=command.connector_id,
            provider_repository_id=created.provider_repository_id,
        )
        if existing is not None:
            created = existing if existing.connected else existing.reconnect(created)
        if not await self._repository.connect_repository(created):
            existing = await self._repository.get_repository_by_provider_id(
                project_id=command.project_id,
                connector_id=command.connector_id,
                provider_repository_id=created.provider_repository_id,
            )
            if existing is None or not existing.connected:
                raise HubApplicationError(
                    "repository_already_connected",
                    "Created GitHub repository is already connected to this project",
                    kind="conflict",
                )
            created = existing
        return CreatePrivateRepositoryResult(
            id=created.id,
            project_id=created.project_id,
            connector_id=created.connection_id,
            provider_repository_id=created.provider_repository_id,
            slug=created.slug.value,
            web_url=created.web_url,
            default_branch=created.default_branch,
        )
