"""Persistence contract for project onboarding state."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from hub.domain.infrastructure.blueprint import HostingBlueprint, HostingBlueprintParameters
from hub.domain.integrations.source_preparation import SourceInspection
from hub.domain.onboarding.project_onboarding import ProjectOnboarding
from hub.domain.services.service import Service


@dataclass(frozen=True, slots=True)
class GeneratedConfigurationFile:
    path: str
    content: str


class HostingConfigurationRenderer(ABC):
    """Render the selected immutable blueprint into reviewed repository files."""

    @abstractmethod
    def render(
        self,
        *,
        blueprint: HostingBlueprint,
        service: Service,
        parameters: HostingBlueprintParameters,
        source_inspection: SourceInspection,
    ) -> tuple[GeneratedConfigurationFile, ...]: ...


class ProjectOnboardingRepository(ABC):
    @abstractmethod
    async def get(self, *, project_id: UUID) -> ProjectOnboarding | None: ...

    @abstractmethod
    async def get_for_update(self, *, project_id: UUID) -> ProjectOnboarding | None: ...

    @abstractmethod
    async def add(self, onboarding: ProjectOnboarding) -> bool: ...

    @abstractmethod
    async def save(self, onboarding: ProjectOnboarding, *, expected_revision: int) -> bool: ...
