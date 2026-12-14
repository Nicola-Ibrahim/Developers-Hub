"""The last verified release serving a persistent service environment."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from hub.domain.delivery.deployment import Deployment, DeploymentExecutionStrategy, DeploymentStatus
from hub.domain.errors import DomainError


@dataclass(frozen=True, slots=True)
class ActiveServiceRelease:
    project_id: UUID
    service_id: UUID
    environment_id: UUID
    deployment_id: UUID
    activated_at: datetime

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, UUID)
            for value in (
                self.project_id,
                self.service_id,
                self.environment_id,
                self.deployment_id,
            )
        ):
            raise DomainError("Active release identities are invalid.")
        if (
            not isinstance(self.activated_at, datetime)
            or self.activated_at.tzinfo is None
            or self.activated_at.utcoffset() is None
        ):
            raise DomainError("Active release activation time must be timezone aware.")

    @classmethod
    def verify(cls, *, deployment: Deployment, service_id: UUID) -> "ActiveServiceRelease":
        if (
            not isinstance(deployment, Deployment)
            or deployment.status is not DeploymentStatus.READY
            or deployment.execution_strategy
            is not DeploymentExecutionStrategy.CUSTOMER_GITHUB_ACTIONS
            or deployment.project_environment_id is None
            or deployment.ready_at is None
        ):
            raise DomainError("Only a verified persistent customer deployment can be active.")
        return cls(
            project_id=deployment.project_id,
            service_id=service_id,
            environment_id=deployment.project_environment_id,
            deployment_id=deployment.id,
            activated_at=deployment.ready_at,
        )
