"""Transactional Platform project registration and first-admin setup."""

from collections.abc import Awaitable, Callable
from uuid import uuid4

from hub.application.projects.register_project.command import (
    RegisterProjectCommand,
)
from hub.application.projects.register_project.handler import (
    RegisterProjectHandler,
)
from hub.application.projects.result import ProjectDetails
from hub.application.shared.errors import (
    PlatformRequestError,
    ledger_unavailable,
)
from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project
from hub.domain.projects.project_access_directory import ProjectAccessDirectory
from hub.domain.projects.project_identifier import ProjectIdentifier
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

    async def execute(self, command: RegisterProjectCommand) -> ProjectDetails:
        try:
            name = ProjectIdentifier(command.name)
            team_name = ProjectIdentifier(command.owning_team)
            environment_names = tuple(EnvironmentName(value) for value in command.environments)
            if not 1 <= len(environment_names) <= 20:
                raise DomainError("Project must define between 1 and 20 environments.")
            if len({item.value for item in environment_names}) != len(environment_names):
                raise DomainError("Project environments must be unique.")
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_registration", "Invalid project registration", 422
            ) from error

        async def register() -> ProjectDetails:
            refs = await self.directory.register_references(name.value, team_name.value)
            project = Project(
                id=refs.project_id,
                name=name,
                owning_team_id=refs.team_id,
                owning_team_name=team_name,
                environments=tuple(
                    Environment(uuid4(), refs.project_id, environment_name)
                    for environment_name in environment_names
                ),
                configured=True,
            )
            return await self.register.execute(project)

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
