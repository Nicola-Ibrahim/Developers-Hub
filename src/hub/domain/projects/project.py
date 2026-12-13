"""Project identity, ownership, configuration, and environments."""

import re
from dataclasses import dataclass, replace
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName

_NAME = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


@dataclass(frozen=True, slots=True)
class ProjectName:
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _NAME.fullmatch(self.value):
            raise DomainError("Project name is invalid.")


@dataclass(frozen=True, slots=True)
class TeamName:
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _NAME.fullmatch(self.value):
            raise DomainError("Team name is invalid.")


@dataclass(frozen=True, slots=True)
class Project:
    id: UUID
    name: ProjectName
    owning_team_id: UUID | None
    owning_team_name: TeamName | None
    environments: tuple[Environment, ...]
    configured: bool

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or not isinstance(self.name, ProjectName):
            raise DomainError("Project identity and name are invalid.")
        if (self.owning_team_id is None) != (self.owning_team_name is None):
            raise DomainError("Project owner identity and name must be set together.")
        if self.owning_team_id is not None and not isinstance(self.owning_team_id, UUID):
            raise DomainError("Project owner identity must be a UUID.")
        if self.owning_team_name is not None and not isinstance(self.owning_team_name, TeamName):
            raise DomainError("Project owner name is invalid.")
        if not isinstance(self.configured, bool):
            raise DomainError("Project configuration state is invalid.")
        if not isinstance(self.environments, tuple) or any(
            not isinstance(item, Environment) for item in self.environments
        ):
            raise DomainError("Project environments must be an immutable tuple of environments.")
        if len({item.name for item in self.environments}) != len(self.environments):
            raise DomainError("Project environments must be unique.")
        if not self.configured and (self.environments or self.owning_team_id is not None):
            raise DomainError("An unconfigured project cannot own team or environment settings.")
        if self.configured:
            if self.owning_team_id is None or self.owning_team_name is None:
                raise DomainError("A configured project must have an owning team.")
            self.validate_environment_names(tuple(item.name for item in self.environments))
        if any(item.project_id != self.id for item in self.environments):
            raise DomainError("Project environments must belong to this project.")
        if len({item.id for item in self.environments}) != len(self.environments):
            raise DomainError("Project environment identities must be unique.")

    @classmethod
    def register(
        cls,
        *,
        project_id: UUID,
        name: ProjectName,
        owning_team_id: UUID,
        owning_team_name: TeamName,
        environment_names: tuple[EnvironmentName, ...],
        environment_ids: tuple[UUID, ...],
    ) -> "Project":
        names = cls.validate_environment_names(environment_names)
        if len(environment_ids) != len(names):
            raise DomainError("Each project environment requires an identity.")
        environments = tuple(
            Environment(environment_id, project_id, environment_name)
            for environment_id, environment_name in zip(environment_ids, names, strict=True)
        )
        return cls(project_id, name, owning_team_id, owning_team_name, environments, True)

    @staticmethod
    def validate_environment_names(
        values: tuple[str | EnvironmentName, ...],
    ) -> tuple[EnvironmentName, ...]:
        names = tuple(
            value if isinstance(value, EnvironmentName) else EnvironmentName(value)
            for value in values
        )
        if not 1 <= len(names) <= 20:
            raise DomainError("Project must define between 1 and 20 environments.")
        if len({item.value for item in names}) != len(names):
            raise DomainError("Project environments must be unique.")
        return names

    def has_same_configuration(self, other: "Project") -> bool:
        return (
            self.id == other.id
            and self.name == other.name
            and self.owning_team_id == other.owning_team_id
            and self.owning_team_name == other.owning_team_name
            and {item.name for item in self.environments}
            == {item.name for item in other.environments}
            and self.configured == other.configured
        )

    def matches_registration(
        self,
        *,
        name: ProjectName,
        owning_team_name: TeamName,
        environment_names: tuple[EnvironmentName, ...],
    ) -> bool:
        if not isinstance(name, ProjectName) or not isinstance(owning_team_name, TeamName):
            raise DomainError("Project registration values are invalid.")
        names = self.validate_environment_names(environment_names)
        return (
            self.configured
            and self.name == name
            and self.owning_team_name == owning_team_name
            and {environment.name for environment in self.environments} == set(names)
        )

    def configure(self, desired: "Project") -> "Project":
        if not isinstance(desired, Project) or not desired.configured:
            raise DomainError("Project configuration must be complete.")
        if self.id != desired.id:
            raise DomainError("Project identity cannot be changed during configuration.")
        if self.configured:
            if not self.has_same_configuration(desired):
                raise DomainError("Project is already configured with different settings.")
            return self
        return desired

    def rename(self, name: ProjectName) -> "Project":
        return Project(
            self.id,
            name,
            self.owning_team_id,
            self.owning_team_name,
            self.environments,
            self.configured,
        )

    def set_environment_maximum_lifetime(
        self, *, environment_id: UUID, maximum_lifetime_seconds: int
    ) -> "Project":
        if not isinstance(environment_id, UUID):
            raise DomainError("Environment identity is invalid.")
        environment = next((item for item in self.environments if item.id == environment_id), None)
        if environment is None:
            raise DomainError("Environment is not part of this project.")
        updated = environment.set_maximum_lifetime(maximum_lifetime_seconds)
        if updated == environment:
            return self
        return replace(
            self,
            environments=tuple(
                updated if item.id == environment_id else item for item in self.environments
            ),
        )
