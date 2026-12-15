"""Publish a reviewed local source archive into a new private GitHub repository."""

import asyncio
from typing import ClassVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretBytes

from hub.application.interfaces.source_control import (
    MAX_SOURCE_ARCHIVE_BYTES,
    MAX_SOURCE_IMPORT_CONTENT_BYTES,
    GitHubProvider,
    SourceArchiveInspector,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.application.source_control.repositories.provider_access import get_installation
from hub.domain.source_control.connected_repository import ConnectedRepository
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class PublishSourceImportResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    import_id: UUID
    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    connected: bool = True


class PublishSourceImportCommand(BaseModel, Command[PublishSourceImportResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="source_control.source_import.publish", resource="source_control"
    )

    project_id: UUID
    connector_id: UUID
    import_id: UUID
    archive_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    repository_name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    description: str | None = Field(default=None, max_length=200)
    exclude_paths: tuple[str, ...] = Field(default=(), max_length=2_000)
    approved_warning_paths: tuple[str, ...] = Field(default=(), max_length=2_000)
    archive: SecretBytes = Field(repr=False)


@external_command_handler(PublishSourceImportCommand, persists_result=True)
class PublishSourceImportHandler:
    def __init__(
        self,
        integrations: SourceControlRepository,
        github: GitHubProvider,
        inspector: SourceArchiveInspector,
    ) -> None:
        self._integrations = integrations
        self._github = github
        self._inspector = inspector

    async def prepare_external(
        self, command: PublishSourceImportCommand
    ) -> ExternalCall[ConnectedRepository]:
        integration = await self._integrations.get_source_control_connection(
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
            self._integrations,
            project_id=command.project_id,
            connector_id=command.connector_id,
        )
        if credential is None:
            raise HubApplicationError(
                "connector_credential_unavailable",
                "The GitHub connector credential is unavailable",
                kind="unavailable",
            )
        archive = command.archive.get_secret_value()
        if len(archive) > MAX_SOURCE_ARCHIVE_BYTES:
            raise self._archive_too_large()
        inspector = self._inspector
        github = self._github

        async def publish() -> ConnectedRepository:
            inspection = await asyncio.to_thread(inspector.inspect, archive)
            if inspection.sha256 != command.archive_sha256:
                raise HubApplicationError(
                    "source_archive_changed",
                    "Uploaded source does not match the reviewed archive",
                    kind="conflict",
                )
            review_files = {item.path: item for item in inspection.files}
            excluded = set(command.exclude_paths)
            approved = set(command.approved_warning_paths)
            if len(excluded) != len(command.exclude_paths) or len(approved) != len(
                command.approved_warning_paths
            ):
                raise self._invalid_decisions()
            if not excluded <= review_files.keys():
                raise self._invalid_decisions()
            warning_paths = {path for path, item in review_files.items() if item.warnings}
            if (
                approved & excluded
                or approved - warning_paths
                or warning_paths != (approved | (warning_paths & excluded))
            ):
                raise self._invalid_decisions()
            repository_metadata_paths = {
                path
                for path, item in review_files.items()
                if "repository_metadata" in item.warnings
            }
            if not repository_metadata_paths <= excluded:
                raise HubApplicationError(
                    "source_import_metadata_excluded",
                    "Git repository metadata must be excluded from a source import",
                    kind="invalid",
                )
            paths = frozenset(review_files.keys() - excluded)
            if not paths or ".developers-hub/source-import.json" in paths:
                raise self._invalid_decisions()
            files = await asyncio.to_thread(inspector.read_files, archive, paths)
            if sum(len(item.content) for item in files) > MAX_SOURCE_IMPORT_CONTENT_BYTES:
                raise self._archive_too_large()
            provider_repository = await github.import_private_repository(
                credential,
                account=integration.account_login,
                name=command.repository_name,
                description=command.description,
                import_id=command.import_id,
                archive_sha256=inspection.sha256,
                files=files,
            )
            if provider_repository.slug.casefold() != (
                f"{integration.account_login}/{command.repository_name}".casefold()
            ):
                raise HubApplicationError(
                    "provider_repository_mismatch",
                    "GitHub repository does not match the connected account",
                    kind="conflict",
                )
            return integration.connect_repository(
                repository_id=uuid4(),
                provider_repository_id=provider_repository.provider_repository_id,
                slug=provider_repository.slug,
                web_url=provider_repository.web_url,
                default_branch=provider_repository.default_branch,
            )

        return ExternalCall(publish)

    async def persist_external(
        self, command: PublishSourceImportCommand, created: ConnectedRepository
    ) -> PublishSourceImportResult:
        if (
            created.project_id != command.project_id
            or created.connection_id != command.connector_id
        ):
            raise HubApplicationError(
                "provider_repository_mismatch",
                "GitHub returned a repository outside the requested project",
                kind="conflict",
            )
        integration = await self._integrations.get_source_control_connection(
            project_id=command.project_id, connector_id=command.connector_id
        )
        if integration is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        if not integration.connected:
            raise HubApplicationError(
                "connector_disconnected",
                "The GitHub connector was disconnected during source import",
                kind="unavailable",
            )
        created = integration.connect_repository(
            repository_id=created.id,
            provider_repository_id=created.provider_repository_id,
            slug=created.slug.value,
            web_url=created.web_url,
            default_branch=created.default_branch,
        )
        existing = await self._integrations.get_repository_by_provider_id(
            project_id=command.project_id,
            connector_id=command.connector_id,
            provider_repository_id=created.provider_repository_id,
        )
        if existing is not None:
            created = existing if existing.connected else existing.reconnect(created)
        if not await self._integrations.connect_repository(created):
            existing = await self._integrations.get_repository_by_provider_id(
                project_id=command.project_id,
                connector_id=command.connector_id,
                provider_repository_id=created.provider_repository_id,
            )
            if existing is None or not existing.connected:
                raise HubApplicationError(
                    "repository_already_connected",
                    "Imported repository could not be connected to this project",
                    kind="conflict",
                )
            created = existing
        return PublishSourceImportResult(
            import_id=command.import_id,
            id=created.id,
            project_id=created.project_id,
            connector_id=created.connection_id,
            provider=created.provider.value,
            provider_repository_id=created.provider_repository_id,
            slug=created.slug.value,
            web_url=created.web_url,
            default_branch=created.default_branch,
            connected=created.connected,
        )

    @staticmethod
    def _invalid_decisions() -> HubApplicationError:
        return HubApplicationError(
            "source_import_review_required",
            "Archive exclusions and warning acknowledgements do not match the reviewed file list",
            kind="invalid",
        )

    @staticmethod
    def _archive_too_large() -> HubApplicationError:
        return HubApplicationError(
            "source_archive_too_large",
            "Source archive exceeds the upload size limit",
            kind="response_too_large",
        )
