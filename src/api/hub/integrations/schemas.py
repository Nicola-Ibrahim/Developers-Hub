"""Public contracts for project integrations."""

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator

from api.core.schemas import Contract


class ConnectProviderRequest(Contract):
    access_token: SecretStr | None = None
    installation_id: int | None = Field(
        default=None, gt=0, le=9_223_372_036_854_775_807, strict=True
    )

    @model_validator(mode="after")
    def require_one_credential_mode(self) -> "ConnectProviderRequest":
        if (self.access_token is None) == (self.installation_id is None):
            raise ValueError("Provide exactly one of access_token or installation_id.")
        return self


class ConnectRepositoryRequest(Contract):
    connector_id: UUID
    provider_repository_id: str = Field(min_length=1, max_length=255)


class CreatePrivateRepositoryRequest(Contract):
    connector_id: UUID
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    description: str | None = Field(default=None, max_length=350)


class RepositoryAccessRequest(Contract):
    role: Literal["editor", "viewer"]


class ConnectorView(Contract):
    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime
    connected: bool


class RepositoryView(Contract):
    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    connected: bool


class AvailableRepositoryView(Contract):
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    private: bool


class RepositoryMemberView(Contract):
    user_id: UUID
    role: str


class SourcePreparationRequest(Contract):
    ref: str = Field(min_length=1, max_length=255)
    application_module: str | None = Field(
        default=None,
        max_length=255,
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$",
        description=(
            "Set module:app explicitly when static FastAPI entry-point detection is ambiguous."
        ),
    )
    dependency_manifest_path: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Set a repository-relative manifest path when the build manifest is ambiguous.",
    )

    @field_validator("ref")
    @classmethod
    def validate_ref(cls, value: str) -> str:
        if value != value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Source reference is invalid")
        return value

    @field_validator("dependency_manifest_path")
    @classmethod
    def validate_dependency_manifest_path(cls, value: str | None) -> str | None:
        if value is not None and (
            not re.fullmatch(r"[A-Za-z0-9._/-]{1,255}", value)
            or any(part in {"", ".", ".."} for part in value.split("/"))
        ):
            raise ValueError("Dependency manifest path is invalid")
        return value


class SourceInspectionView(Contract):
    commit_sha: str
    archive_sha256: str
    expanded_size_bytes: int
    application_type: str
    detected_frameworks: tuple[str, ...]
    dockerfile_paths: tuple[str, ...]
    dependency_manifest_paths: tuple[str, ...]
    ci_workflow_paths: tuple[str, ...]
    deployment_configuration_paths: tuple[str, ...]
    warnings: tuple[str, ...]
    path_lists_truncated: bool
    manifest_scan_limited: bool
    application_module: str | None
    dependency_manifest_path: str | None


class SourcePreparationView(Contract):
    preparation_id: UUID
    project_id: UUID
    repository_id: UUID
    requested_ref: str
    status: str
    generation: int
    attempts: int
    created_at: datetime
    completed_at: datetime | None
    failure_code: str | None
    application_module: str | None
    dependency_manifest_path: str | None
    inspection: SourceInspectionView | None
