"""Project persistence contracts grouped by project use cases."""

from abc import ABC, abstractmethod
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.projects.membership import ProjectMembership, ProjectRole
from hub.domain.projects.project import Project


class EnvironmentProjection(BaseModel):
    """Environment columns returned by project read queries."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    id: UUID
    name: str


class ProjectProjection(BaseModel):
    """Project read model returned by persistence adapters."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    name: str
    owning_team_id: UUID | None
    owning_team_name: str | None
    configured: bool
    environments: tuple[EnvironmentProjection, ...]


class ProjectRepository(ABC):
    @abstractmethod
    async def get(self, project_id: UUID) -> Project | None: ...

    @abstractmethod
    async def add(self, project: Project) -> None: ...

    @abstractmethod
    async def save(self, project: Project) -> bool: ...

    @abstractmethod
    async def get_project(self, project_id: UUID) -> ProjectProjection | None: ...

    @abstractmethod
    async def list_projects(self, user_id: UUID) -> tuple[ProjectProjection, ...]: ...


class ProjectMembershipRepository(ABC):
    @abstractmethod
    async def membership_state(
        self, *, user_id: UUID, project_id: UUID
    ) -> tuple[bool, ProjectRole | None, int]: ...

    @abstractmethod
    async def save_membership(
        self,
        *,
        membership: ProjectMembership | None,
        user_id: UUID,
        project_id: UUID,
    ) -> None: ...

    @abstractmethod
    async def list_project_members(
        self, *, project_id: UUID
    ) -> tuple[tuple[UUID, str, str, bool], ...]: ...
