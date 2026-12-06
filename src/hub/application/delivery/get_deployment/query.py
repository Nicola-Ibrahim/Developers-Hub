from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from hub.application.interfaces.delivery import DeploymentDetails
from hub.application.shared.dto import AccessContext
from shared.mediator import Query


class GetDeployment(BaseModel, Query[DeploymentDetails]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization_action: ClassVar[str] = "delivery.deployments.get"
    access: AccessContext
    repository_id: UUID
    deployment_id: str = Field(pattern=r"^[0-9]{1,20}$")
