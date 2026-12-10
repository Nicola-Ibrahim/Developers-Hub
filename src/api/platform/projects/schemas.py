"""Project HTTP response models."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from api.core.schemas import Contract


class EnvironmentView(Contract):
    id: UUID
    name: str


class ProjectView(Contract):
    project_id: UUID
    name: str
    owning_team_id: UUID | None
    owning_team_name: str | None
    configured: bool
    environments: list[EnvironmentView]


class ProjectUpdateBody(Contract):
    name: str = Field(min_length=1, max_length=100)


class MembershipBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["developer", "admin"]


class ProjectMemberView(Contract):
    user_id: UUID
    username: str
    role: str
    is_active: bool
