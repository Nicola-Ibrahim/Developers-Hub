"""Application contracts grouped by capability."""

from abc import ABC, abstractmethod
from uuid import UUID

from devops_platform.application.projects.result import ProjectRegistrationDetails
from devops_platform.domain.value_objects.project_registration import ProjectRegistration


class ProjectRegistrationRepository(ABC):
    @abstractmethod
    async def find_project(self, project_id: UUID) -> ProjectRegistrationDetails | None: ...

    @abstractmethod
    async def register_project(
        self, registration: ProjectRegistration, project_id: UUID, team_id: UUID
    ) -> ProjectRegistrationDetails: ...
