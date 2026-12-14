"""Persistence contract for project onboarding state."""

from abc import ABC, abstractmethod
from uuid import UUID

from hub.domain.onboarding.project_onboarding import ProjectOnboarding


class ProjectOnboardingRepository(ABC):
    @abstractmethod
    async def get(self, *, project_id: UUID) -> ProjectOnboarding | None: ...

    @abstractmethod
    async def get_for_update(self, *, project_id: UUID) -> ProjectOnboarding | None: ...

    @abstractmethod
    async def add(self, onboarding: ProjectOnboarding) -> bool: ...

    @abstractmethod
    async def save(self, onboarding: ProjectOnboarding, *, expected_revision: int) -> bool: ...
