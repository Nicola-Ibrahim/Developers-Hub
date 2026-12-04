"""Transactional Platform project registration and first-admin setup."""

from collections.abc import Awaitable, Callable

from devops_platform.application.projects.register_project.command import RegisterProjectCommand
from devops_platform.application.projects.register_project.handler import (
    RegisterProjectHandler,
)
from devops_platform.application.projects.result import ProjectRegistrationDetails
from devops_platform.application.shared.errors import PlatformRequestError, ledger_unavailable
from devops_platform.domain.errors import DomainError
from devops_platform.domain.interfaces.project_access_directory import ProjectAccessDirectory
from devops_platform.domain.value_objects.environment_name import EnvironmentName
from devops_platform.domain.value_objects.project_identifier import ProjectIdentifier
from devops_platform.domain.value_objects.project_registration import ProjectRegistration
from devops_platform.domain.value_objects.repository_slug import RepositorySlug
from shared.application.interfaces.unit_of_work import UnitOfWork
from shared.db.unit_of_work import DatabaseUnavailable, SqlAlchemyUnitOfWork


class RegisterProjectCommandHandler:
    def __init__(
        self,
        directory: ProjectAccessDirectory,
        register: RegisterProjectHandler,
        unit: UnitOfWork,
    ) -> None:
        self.directory = directory
        self.register = register
        self.unit = unit

    async def execute(self, command: RegisterProjectCommand) -> ProjectRegistrationDetails:
        try:
            registration = ProjectRegistration(
                ProjectIdentifier(command.name),
                ProjectIdentifier(command.owning_team),
                RepositorySlug(command.repository),
                tuple(EnvironmentName(name) for name in command.environments),
            )
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_registration", "Invalid project registration", 422
            ) from error

        async def register() -> ProjectRegistrationDetails:
            refs = await self.directory.register_references(
                registration.name.value, registration.owning_team.value
            )
            return await self.register.execute(registration, refs.project_id, refs.team_id)

        return await self.unit.run(register, lambda result: result)


class ProjectUnitOfWork(UnitOfWork):
    def __init__(self, unit: SqlAlchemyUnitOfWork) -> None:
        self._unit = unit

    async def run[T, R](
        self, action: Callable[[], Awaitable[T]], materialize: Callable[[T], R]
    ) -> R:
        try:
            return await self._unit.run(action, materialize)
        except DatabaseUnavailable as error:
            raise ledger_unavailable() from error
