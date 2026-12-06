"""Public contracts for project integrations."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr

from api.core.schemas import Contract


class ConnectProviderRequest(Contract):
    access_token: SecretStr


class ConnectRepositoryRequest(Contract):
    connector_id: UUID
    provider_repository_id: str = Field(min_length=1, max_length=255)


class RepositoryAccessRequest(Contract):
    role: Literal["editor", "viewer"]


class ConnectorView(Contract):
    id: UUID
    project_id: UUID
    provider: str
    account: str
    connected_by: UUID
    connected_at: datetime


class RepositoryView(Contract):
    id: UUID
    project_id: UUID
    connector_id: UUID
    provider: str
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str


class AvailableRepositoryView(Contract):
    provider_repository_id: str
    slug: str
    web_url: str
    default_branch: str
    private: bool


class RepositoryMemberView(Contract):
    user_id: UUID
    role: str
