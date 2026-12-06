"""One deployment of an application into a project environment."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from hub.domain.software_delivery.image_digest import ImageDigest

DeploymentStatus = Literal["pending", "running", "succeeded", "failed", "deleted"]


@dataclass(frozen=True, slots=True)
class Deployment:
    id: UUID
    application_id: UUID
    environment_id: UUID
    image: ImageDigest
    target_id: str
    status: DeploymentStatus
    created_at: datetime
    url: str | None = None
