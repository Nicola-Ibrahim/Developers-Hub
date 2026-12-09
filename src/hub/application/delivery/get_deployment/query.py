from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.delivery import DeploymentDetails
from shared.mediator import Query


class GetDeploymentQuery(BaseModel, Query[DeploymentDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.deployments.get"
    authorization_resource: ClassVar[str] = "workflow"
    actor_id: UUID | None = None
    project_id: UUID | None = None
    repository_id: UUID
    deployment_id: str = Field(pattern=r"^[0-9]{1,20}$")
