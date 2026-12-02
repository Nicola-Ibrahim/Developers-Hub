"""Project HTTP response models."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from api.core.schemas import Contract


class EnvironmentView(Contract):
    id: UUID
    name: str


class ProjectRegistrationView(Contract):
    project_id: UUID
    name: str
    owning_team_id: UUID | None
    owning_team_name: str | None
    repository: str | None
    configured: bool
    environments: list[EnvironmentView]


class MembershipBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["developer", "admin"]


class ProjectMemberView(Contract):
    user_id: UUID = Field(alias="userId")
    user_name: str = Field(alias="userName")
    role: str
    active: bool
