from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.interfaces.delivery import DeploymentDetails
from shared.mediator import Query


class ListDeploymentsQuery(BaseModel, Query[tuple[DeploymentDetails, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.deployments.list"
    authorization_resource: ClassVar[str] = "workflow"
    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
