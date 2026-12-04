"""Validated project configuration and its environment collection."""

from dataclasses import dataclass

from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.environment_name import EnvironmentName
from devops_platform.domain.value_objects.project_identifier import ProjectIdentifier
from devops_platform.domain.value_objects.repository_slug import RepositorySlug


@dataclass(frozen=True, slots=True)
class ProjectRegistration:
    name: ProjectIdentifier
    owning_team: ProjectIdentifier
    repository: RepositorySlug
    environments: tuple[EnvironmentName, ...]

    def __post_init__(self) -> None:
        if len(self.repository.value) > 200:
            raise DomainError("Repository identity is invalid.")
        if not 1 <= len(self.environments) <= 20:
            raise DomainError("Project must define between 1 and 20 environments.")
        if len({environment.value for environment in self.environments}) != len(self.environments):
            raise DomainError("Project environments must be unique.")
