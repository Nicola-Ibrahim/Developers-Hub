"""Project persistence contracts grouped by project use cases."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from hub.application.projects.list_project_members.query import ProjectMemberDetails
from hub.application.projects.result import ProjectDetails
from hub.domain.projects.project import Project
from hub.domain.projects.project_role import ProjectRole


class ProjectRepository(ABC):
    @abstractmethod
    async def create_project(self, project: Project) -> ProjectDetails: ...

    @abstractmethod
    async def update_project(self, project: Project) -> ProjectDetails: ...

    @abstractmethod
    async def get_project(self, project_id: UUID) -> ProjectDetails | None: ...

    @abstractmethod
    async def list_projects(self, user_id: UUID) -> tuple[ProjectDetails, ...]: ...


class ProjectMembershipRepository(ABC):
    @abstractmethod
    async def bootstrap_project_admin(
        self, *, user_id: UUID, project_id: UUID, now: datetime
    ) -> None: ...

    @abstractmethod
    async def set_membership(
        self,
        *,
        actor_id: UUID,
        user_id: UUID,
        project_id: UUID,
        role: ProjectRole | None,
        now: datetime,
    ) -> None: ...

    @abstractmethod
    async def list_project_members(
        self, *, project_id: UUID
    ) -> tuple[ProjectMemberDetails, ...]: ...
