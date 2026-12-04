"""Outer transaction boundary and durable worker for application delivery."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from typing import TypeVar
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devops_platform.application.interfaces.software_delivery import (
    ApplicationDeliveryFailure,
    ApplicationDeployer,
    ApprovedImageCatalog,
    RepositoryProvisioner,
    ResourceProvisioner,
    TemplateCatalog,
)
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.execute_delivery_step.handler import (
    ExecuteDeliveryStepHandler,
)
from devops_platform.application.software_delivery.shared.models import (
    DeliveryClaim,
    DeliveryResult,
)
from devops_platform.infra.persistence.repositories.delivery import (
    SQLAlchemyApplicationDeliveryRepository,
)
from shared.authorization.interfaces import AuthorizationUnavailable
from shared.db.unit_of_work import DatabaseUnavailable, SqlAlchemyUnitOfWork

T = TypeVar("T")
R = TypeVar("R")


class ApplicationDeliveryHost:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        templates: TemplateCatalog,
        images: ApprovedImageCatalog,
        repositories: RepositoryProvisioner | None = None,
        resources: ResourceProvisioner | None = None,
        deployer: ApplicationDeployer | None = None,
        *,
        effect_guard: Callable[[UUID], AbstractAsyncContextManager[bool]],
    ) -> None:
        self.effect_guard = effect_guard
        self.sessions = sessions
        self.template_catalog = templates
        self.images = images
        self.repositories = repositories
        self.resources = resources
        self.deployer = deployer

    async def process_step(self, step_id: UUID) -> bool:
        """Claim and process one durable delivery step by its stable identifier."""
        now = datetime.now(UTC)
        claim = await self._worker_transaction(
            lambda repo: repo.claim_step_by_id(step_id, now, 30), lambda result: result
        )
        if claim is None:
            return False
        await self._process_claim(claim)
        return True

    async def due_delivery_step_ids(self, limit: int = 100) -> list[tuple[UUID, int]]:
        """List bounded eligible work so the scheduler can restore missing tasks."""
        if limit < 1:
            raise ValueError("limit must be positive")
        now = datetime.now(UTC)

        async def recover(
            repository: SQLAlchemyApplicationDeliveryRepository,
        ) -> list[tuple[UUID, int]]:
            # Preview expiry may create cleanup work; scan it in the same committed
            # transaction so the scheduler can enqueue the new durable step.
            await repository.expire_previews(now, limit)
            return await repository.due_step_ids(now, limit)

        return await self._worker_transaction(recover, list)

    async def _process_claim(self, claim: DeliveryClaim) -> None:
        heartbeat = asyncio.create_task(self._heartbeat(claim))
        try:
            async with self.effect_guard(claim.application_id) as acquired:
                if not acquired:
                    await self._record_failure(claim, "application_busy", True)
                    return
                current = await self._worker_transaction(
                    lambda repo: repo.effect_is_current(claim, datetime.now(UTC)), bool
                )
                if not current:
                    return
                # Keep ownership through completion writes, so another deployment
                # cannot remove this effect while its result is still uncertain.
                await self._execute_and_complete(claim)
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    async def _execute_and_complete(self, claim: DeliveryClaim) -> None:
        try:
            result = await self._effect_executor().execute(claim)
        except AuthorizationUnavailable:
            await self._record_failure(claim, "authorization_unavailable", True)
        except ApplicationDeliveryFailure as error:
            await self._record_failure(claim, error.code, error.retryable)
        except asyncio.CancelledError:
            raise
        except Exception:
            await self._record_failure(claim, "delivery_provider_failure", True)
        else:
            await self._record_success(claim, result)

    async def _heartbeat(self, claim: DeliveryClaim) -> None:
        while True:
            await asyncio.sleep(8)
            alive = await self._worker_transaction(
                lambda repo: repo.heartbeat_step(claim, datetime.now(UTC), 30), bool
            )
            if not alive:
                return

    async def _record_success(self, claim: DeliveryClaim, result: DeliveryResult) -> None:
        await self._worker_transaction(
            lambda repo: repo.complete_step(claim, result, datetime.now(UTC)), bool
        )

    async def _record_failure(self, claim: DeliveryClaim, code: str, retryable: bool) -> None:
        backoff = min(300, 2 ** min(claim.attempts, 8))
        await self._worker_transaction(
            lambda repo: repo.fail_step(claim, code, datetime.now(UTC), backoff, retryable),
            bool,
        )

    async def _worker_transaction(
        self,
        action: Callable[[SQLAlchemyApplicationDeliveryRepository], Awaitable[T]],
        present: Callable[[T], R],
    ) -> R:
        try:
            session = self.sessions()
            return await SqlAlchemyUnitOfWork(session).run(
                lambda: action(SQLAlchemyApplicationDeliveryRepository(session)), present
            )
        except DatabaseUnavailable as error:
            raise PlatformRequestError(
                "delivery_unavailable", "Application delivery database is unavailable", 503
            ) from error

    def _effect_executor(self) -> ExecuteDeliveryStepHandler:
        return ExecuteDeliveryStepHandler(
            self.template_catalog,
            self.images,
            self.repositories,
            self.resources,
            self.deployer,
        )
