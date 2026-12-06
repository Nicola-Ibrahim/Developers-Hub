"""Project identity, owning team, and configured deployment environments."""

from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment
from hub.domain.projects.project_identifier import ProjectIdentifier


@dataclass(frozen=True, slots=True)
class Project:
    id: UUID
    name: ProjectIdentifier
    owning_team_id: UUID | None
    owning_team_name: ProjectIdentifier | None
    environments: tuple[Environment, ...]
    configured: bool

    def __post_init__(self) -> None:
        if self.configured and not 1 <= len(self.environments) <= 20:
            raise DomainError("Project must define between 1 and 20 environments.")
        if len({item.name.value for item in self.environments}) != len(self.environments):
            raise DomainError("Project environments must be unique.")
        if any(item.project_id != self.id for item in self.environments):
            raise DomainError("Project environments must belong to this project.")
