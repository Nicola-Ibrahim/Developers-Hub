from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.integrations import ProviderIntegrationDetails
from shared.mediator import Query


class ListProviderIntegrationsQuery(BaseModel, Query[tuple[ProviderIntegrationDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "integrations.provider.list"
    authorization_resource: ClassVar[str] = "repository"

    project_id: UUID | None = None
