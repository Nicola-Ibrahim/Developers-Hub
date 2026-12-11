"""Project persistence contracts grouped by project use cases."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from hub.domain.projects.membership import ProjectMembership, ProjectRole
from hub.domain.projects.project import Project


@dataclass(frozen=True, slots=True)
class ProjectReferences:
    project_id: UUID
    team_id: UUID


class ProjectRepository(ABC):
    @abstractmethod
    async def register_references(self, project_name: str, team_name: str) -> ProjectReferences: ...

    @abstractmethod
    async def get(self, project_id: UUID) -> Project | None: ...

    @abstractmethod
    async def add(self, project: Project) -> None: ...

    @abstractmethod
    async def save(self, project: Project) -> bool: ...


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
