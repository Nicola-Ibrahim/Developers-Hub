"""Application contracts grouped by capability."""

from abc import ABC, abstractmethod
from uuid import UUID

from hub.application.projects.result import ProjectDetails
from hub.domain.projects.project import Project


class ProjectRepository(ABC):
    @abstractmethod
    async def find_project(self, project_id: UUID) -> ProjectDetails | None: ...

    @abstractmethod
    async def register_project(self, project: Project) -> ProjectDetails: ...
