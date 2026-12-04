"""Register an approved project and its environments."""

from uuid import UUID

from devops_platform.application.interfaces.projects import ProjectRegistrationRepository
from devops_platform.application.projects.result import ProjectRegistrationDetails
from devops_platform.domain.value_objects.project_registration import ProjectRegistration


class RegisterProjectHandler:
    def __init__(self, repository: ProjectRegistrationRepository) -> None:
        self.repository = repository

    async def execute(
        self, registration: ProjectRegistration, project_id: UUID, team_id: UUID
    ) -> ProjectRegistrationDetails:
        return await self.repository.register_project(registration, project_id, team_id)
