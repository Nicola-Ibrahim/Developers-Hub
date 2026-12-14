"""Public contracts for project integrations."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, model_validator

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
