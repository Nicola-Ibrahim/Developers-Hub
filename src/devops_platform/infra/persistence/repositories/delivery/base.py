"""Shared transaction and ownership rules for delivery repository parts."""

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import (
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.infra.persistence.models.delivery import (
    ApplicationDeliveryIdempotencyRow,
    ApplicationRow,
)
from devops_platform.infra.persistence.outbox import enqueue_delivery_step


class DeliveryRepositoryBase:
    """Use the caller-owned ACTION session; never commit independently."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _idempotency(
        self, access: AccessContext, route: str, key: str
    ) -> ApplicationDeliveryIdempotencyRow | None:
        return cast(
            ApplicationDeliveryIdempotencyRow | None,
            await self.session.scalar(
                select(ApplicationDeliveryIdempotencyRow).where(
                    ApplicationDeliveryIdempotencyRow.user_id == access.user_id,
                    ApplicationDeliveryIdempotencyRow.project_id == access.project_id,
                    ApplicationDeliveryIdempotencyRow.route == route,
                    ApplicationDeliveryIdempotencyRow.key == key,
                ),
            ),
        )

    async def _record_idempotency(
        self,
        access: AccessContext,
        route: str,
        key: str,
        request_hash: str,
        application_id: UUID,
        result_id: UUID,
        now: datetime,
    ) -> None:
        self.session.add(
            ApplicationDeliveryIdempotencyRow(
                user_id=access.user_id,
                project_id=access.project_id,
                route=route,
                key=key,
                request_hash=request_hash,
                application_id=application_id,
                result_id=result_id,
                created_at=now,
            )
        )

    async def _owned_application(
        self, access: AccessContext, application_id: UUID, write: bool, allow_closed: bool = False
    ) -> ApplicationRow:
        app = await self.session.scalar(
            select(ApplicationRow)
            .where(
                ApplicationRow.id == application_id,
                ApplicationRow.project_id == access.project_id,
            )
            .with_for_update(read=not write)
        )
        if app is None:
            raise PlatformRequestError("application_not_found", "Application was not found", 404)
        if write and not allow_closed and app.status in {"deleting", "deleted"}:
            raise PlatformRequestError(
                "application_closed", "Application cleanup is in progress or complete", 409
            )
        return app

    @staticmethod
    def _require_preview_open(app: ApplicationRow, now: datetime) -> None:
        if app.status in {"deleting", "deleted"} or (
            app.expires_at is not None and app.expires_at <= now
        ):
            raise PlatformRequestError(
                "application_closed", "Application cleanup is in progress or complete", 409
            )

    async def _enqueue_step_wakeup(self, step_id: UUID, available_at: datetime) -> None:
        await enqueue_delivery_step(self.session, step_id, available_at)
