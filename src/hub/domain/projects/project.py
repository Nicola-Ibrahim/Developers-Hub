"""Project identity, owning team, and configured deployment environments."""

from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project_identifier import ProjectIdentifier


@dataclass(frozen=True, slots=True)
class Project:
    id: UUID
    name: ProjectIdentifier
    owning_team_id: UUID | None
    owning_team_name: ProjectIdentifier | None
    environments: tuple[Environment, ...]
    configured: bool

    @staticmethod
    def require_valid_environment_names(names: tuple[EnvironmentName, ...]) -> None:
        if not 1 <= len(names) <= 20:
            raise DomainError("Project must define between 1 and 20 environments.")
        if len({item.value for item in names}) != len(names):
            raise DomainError("Project environments must be unique.")

    def __post_init__(self) -> None:
        if self.configured:
            self.require_valid_environment_names(tuple(item.name for item in self.environments))
        if any(item.project_id != self.id for item in self.environments):
            raise DomainError("Project environments must belong to this project.")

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

    def configure(self, desired: "Project") -> "Project":
        if self.id != desired.id:
            raise DomainError("Project identity cannot be changed during configuration.")
        if self.configured and not self.has_same_configuration(desired):
            raise DomainError("Project is already configured with different settings.")
        return desired

    def rename(self, name: ProjectIdentifier) -> "Project":
        return Project(
            self.id,
            name,
            self.owning_team_id,
            self.owning_team_name,
            self.environments,
            self.configured,
        )
