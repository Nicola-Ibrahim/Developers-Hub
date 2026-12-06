"""DeliveryOperations for Developer Platform persistence."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import (
    and_,
    or_,
    select,
    update,
)
from sqlalchemy.orm import aliased

from hub.application.shared.dto import AccessContext
from hub.application.shared.errors import PlatformRequestError
from hub.application.software_delivery.shared.models import (
    DeliveryClaim,
    DeliveryResult,
    DeliveryStepDetails,
)
from hub.domain.errors import DomainError
from hub.domain.software_delivery.application_delivery import (
    ApplicationDelivery,
)
from hub.domain.software_delivery.workflow_run import WorkflowRun
from hub.infra.persistence.models.delivery import (
    ApplicationDeliveryStepRow,
    ApplicationDeploymentRow,
    ApplicationRow,
)
from hub.infra.persistence.models.resources import (
    Resource,
)

from .mappings import _domain_application, _domain_step, _step
from .previews import PreviewWorkflow


class DeliveryOperations(PreviewWorkflow):
    """Repository methods grouped by their delivery workflow responsibility."""

    async def retry_step(
        self, access: AccessContext, application_id: UUID, step_id: UUID, now: datetime
    ) -> DeliveryStepDetails:
        app = await self._owned_application(access, application_id, write=True, allow_closed=True)
        row = await self.session.scalar(
            select(ApplicationDeliveryStepRow)
            .where(
                ApplicationDeliveryStepRow.id == step_id,
                ApplicationDeliveryStepRow.application_id == application_id,
            )
            .with_for_update()
        )
        if row is None:
            raise PlatformRequestError(
                "delivery_step_not_found", "Delivery step was not found", 404
            )
        if row.status == "succeeded":
            return _step(row)
        if row.kind != "preview_cleanup" and (
            app.status in {"deleting", "deleted"}
            or (app.expires_at is not None and app.expires_at <= now)
        ):
            raise PlatformRequestError(
                "application_closed", "Application cleanup is in progress or complete", 409
            )
        if (
            row.status == "running"
            and row.claim_expires_at is not None
            and row.claim_expires_at > now
        ):
            raise PlatformRequestError(
                "delivery_step_running", "Delivery step is still running", 409
            )
        try:
            updated_delivery = ApplicationDelivery(
                _domain_application(app),
                WorkflowRun(app.id, app.id, (_domain_step(row),)),
            ).retry(row.id, now)
        except DomainError as exc:
            raise PlatformRequestError(
                "application_closed", "Application cleanup is in progress or complete", 409
            ) from exc
        updated_application = updated_delivery.application
        updated_step = updated_delivery.steps[0]
        row.status = updated_step.status
        row.error_code = updated_step.error_code
        row.next_attempt_at = now
        row.claim_token = None
        row.claim_expires_at = None
        row.updated_at = updated_step.updated_at
        app.status = updated_application.status
        app.updated_at = updated_application.updated_at
        if row.kind == "deployment":
            deployment_id = row.request_payload.get("deployment_id")
            if deployment_id:
                deployment = await self.session.get(
                    ApplicationDeploymentRow, UUID(str(deployment_id))
                )
                if deployment is not None:
                    deployment.status = "pending"
                    deployment.completed_at = None
        if row.status == "pending":
            await self._enqueue_step_wakeup(row.id, row.next_attempt_at)
        return _step(row)

    async def claim_step(self, now: datetime, lease_seconds: int) -> DeliveryClaim | None:
        return await self._claim_step(now, lease_seconds)

    async def claim_step_by_id(
        self, step_id: UUID, now: datetime, lease_seconds: int
    ) -> DeliveryClaim | None:
        """Claim a specific due step while applying the same dependency rules as polling."""
        return await self._claim_step(now, lease_seconds, step_id=step_id)

    async def due_step_ids(self, now: datetime, limit: int) -> list[tuple[UUID, int]]:
        """Return bounded, currently eligible work for outbox recovery scans."""
        if limit < 1:
            raise ValueError("limit must be positive")
        step_row = ApplicationDeliveryStepRow
        prerequisite = aliased(ApplicationDeliveryStepRow)
        blocked = (
            select(prerequisite.id)
            .where(
                prerequisite.application_id == step_row.application_id,
                or_(
                    and_(
                        step_row.kind.in_(("deployment", "resource", "template_update")),
                        prerequisite.kind == "repository",
                        prerequisite.status != "succeeded",
                    ),
                    and_(
                        step_row.kind == "deployment",
                        prerequisite.kind == "resource",
                        prerequisite.status != "succeeded",
                    ),
                    and_(
                        step_row.kind == "preview_cleanup",
                        prerequisite.kind != "preview_cleanup",
                        prerequisite.status.in_(("pending", "running")),
                    ),
                ),
            )
            .exists()
        )
        due = and_(
            ApplicationDeliveryStepRow.next_attempt_at <= now,
            or_(
                ApplicationDeliveryStepRow.status == "pending",
                and_(
                    ApplicationDeliveryStepRow.status == "running",
                    ApplicationDeliveryStepRow.claim_expires_at <= now,
                ),
            ),
        )
        rows = await self.session.execute(
            select(ApplicationDeliveryStepRow.id, ApplicationDeliveryStepRow.attempts)
            .where(due, ~blocked)
            .order_by(
                ApplicationDeliveryStepRow.next_attempt_at, ApplicationDeliveryStepRow.created_at
            )
            .limit(limit)
        )
        return [(step_id, attempts) for step_id, attempts in rows.all()]

    async def _claim_step(
        self, now: datetime, lease_seconds: int, *, step_id: UUID | None = None
    ) -> DeliveryClaim | None:
        step_row = ApplicationDeliveryStepRow
        prerequisite = aliased(ApplicationDeliveryStepRow)
        blocked = (
            select(prerequisite.id)
            .where(
                prerequisite.application_id == step_row.application_id,
                or_(
                    and_(
                        step_row.kind.in_(("deployment", "resource", "template_update")),
                        prerequisite.kind == "repository",
                        prerequisite.status != "succeeded",
                    ),
                    and_(
                        step_row.kind == "deployment",
                        prerequisite.kind == "resource",
                        prerequisite.status != "succeeded",
                    ),
                    and_(
                        step_row.kind == "preview_cleanup",
                        prerequisite.kind != "preview_cleanup",
                        prerequisite.status.in_(("pending", "running")),
                    ),
                ),
            )
            .exists()
        )
        due = and_(
            ApplicationDeliveryStepRow.next_attempt_at <= now,
            or_(
                ApplicationDeliveryStepRow.status == "pending",
                and_(
                    ApplicationDeliveryStepRow.status == "running",
                    ApplicationDeliveryStepRow.claim_expires_at <= now,
                ),
            ),
        )
        candidate_query = select(ApplicationDeliveryStepRow.id).where(due, ~blocked)
        if step_id is not None:
            candidate_query = candidate_query.where(ApplicationDeliveryStepRow.id == step_id)
        else:
            candidate_query = candidate_query.order_by(
                ApplicationDeliveryStepRow.next_attempt_at, ApplicationDeliveryStepRow.created_at
            ).limit(100)
        candidates = await self.session.scalars(candidate_query)
        for step_id in candidates:
            # Lock order is application -> step across close, expiry, claim and
            # completion. The initial query only gathers IDs; both rows are
            # revalidated under locks before a claim is issued.
            app = await self.session.scalar(
                select(ApplicationRow)
                .where(
                    ApplicationRow.id
                    == select(ApplicationDeliveryStepRow.application_id)
                    .where(ApplicationDeliveryStepRow.id == step_id)
                    .scalar_subquery()
                )
                .with_for_update(skip_locked=True)
            )
            if app is None:
                continue
            step = await self.session.scalar(
                select(ApplicationDeliveryStepRow)
                .where(
                    ApplicationDeliveryStepRow.id == step_id,
                    ApplicationDeliveryStepRow.application_id == app.id,
                )
                .with_for_update(skip_locked=True)
            )
            if step is None:
                continue
            if not (
                step.next_attempt_at <= now
                and (
                    step.status == "pending"
                    or (
                        step.status == "running"
                        and step.claim_expires_at is not None
                        and step.claim_expires_at <= now
                    )
                )
            ):
                continue
            if await self.session.scalar(
                select(blocked).select_from(step_row).where(step_row.id == step.id)
            ):
                continue
            if step.kind != "preview_cleanup" and app.status in {"deleting", "deleted"}:
                # Pending attempts>0 are retries of effects already started; replay
                # with the same key to recover their stable result. Never start a new
                # step after closure.
                if step.status != "running" and not (
                    step.status == "pending" and step.attempts > 0
                ):
                    step.status = "failed"
                    step.error_code = "preview_closed"
                    step.updated_at = now
                    continue
            elif (
                step.kind != "preview_cleanup"
                and app.expires_at is not None
                and app.expires_at <= now
            ):
                app.status = "deleting"
                app.updated_at = now
                if step.status == "pending" and step.attempts == 0:
                    step.status = "failed"
                    step.error_code = "preview_expired"
                    step.updated_at = now
                    await self._queue_preview_cleanup(app, now)
                    continue
            step.status = "running"
            step.attempts += 1
            step.claim_token = uuid4()
            step.claim_expires_at = now + timedelta(seconds=lease_seconds)
            step.heartbeat_at = now
            step.updated_at = now
            payload = dict(step.request_payload)
            if step.kind == "deployment" and payload.get("resource_id") is None:
                payload["resource_id"] = str(app.resource_id) if app.resource_id else None
            return DeliveryClaim(
                step_id=step.id,
                application_id=app.id,
                project_id=app.project_id,
                environment_id=app.environment_id,
                owner_id=app.owner_id,
                application_name=app.name,
                template_id=app.template_id,
                template_version=app.template_version,
                kind=step.kind,  # type: ignore[arg-type]
                idempotency_key=step.idempotency_key,
                claim_token=step.claim_token,
                attempts=step.attempts,
                payload=payload,
            )
        return None

    async def effect_is_current(self, claim: DeliveryClaim, now: datetime) -> bool:
        step, app = await self._claimed_rows(claim, now)
        return step is not None and app is not None

    async def heartbeat_step(self, claim: DeliveryClaim, now: datetime, lease_seconds: int) -> bool:
        result = await self.session.execute(
            update(ApplicationDeliveryStepRow)
            .where(
                ApplicationDeliveryStepRow.id == claim.step_id,
                ApplicationDeliveryStepRow.status == "running",
                ApplicationDeliveryStepRow.claim_token == claim.claim_token,
                ApplicationDeliveryStepRow.claim_expires_at > now,
            )
            .values(
                heartbeat_at=now,
                claim_expires_at=now + timedelta(seconds=lease_seconds),
                updated_at=now,
            )
        )
        return bool(getattr(result, "rowcount", 0))

    async def complete_step(
        self, claim: DeliveryClaim, result: DeliveryResult, now: datetime
    ) -> bool:
        step, app = await self._claimed_rows(claim, now)
        if step is None or app is None:
            return False
        step.error_code = None
        step.claim_token = None
        step.claim_expires_at = None
        step.updated_at = now
        if claim.kind == "repository":
            step.status = "succeeded"
            app.repository_url = result.repository_url
        elif claim.kind == "resource":
            if result.resource_id is None:
                raise PlatformRequestError(
                    "delivery_result_invalid", "Resource step returned no resource", 500
                )
            resource = await self.session.scalar(
                select(Resource).where(
                    Resource.id == result.resource_id,
                    Resource.project_id == app.project_id,
                    Resource.environment_id == app.environment_id,
                    Resource.owner_id == app.owner_id,
                )
            )
            if resource is None:
                raise PlatformRequestError(
                    "resource_not_found", "Requested resource was not found", 404
                )
            app.resource_id = result.resource_id
            if app.is_preview and app.status == "deleting":
                # A close/expiry raced the external request. Its stable ID is now
                # durable and cleanup can safely own deletion.
                step.status = "succeeded"
                await self._queue_preview_cleanup(app, now)
            elif resource.status == "ready" and resource.desired_state == "running":
                step.status = "succeeded"
            else:
                # Keep deployments blocked until the durable resource row is ready.
                step.status = "pending"
                step.next_attempt_at = now + timedelta(seconds=5)
                await self._enqueue_step_wakeup(step.id, step.next_attempt_at)
        elif claim.kind == "deployment":
            deployment_id = result.deployment_id
            if deployment_id is None:
                raise PlatformRequestError(
                    "delivery_result_invalid", "Deployment result is missing", 500
                )
            deployment = await self.session.get(ApplicationDeploymentRow, deployment_id)
            if deployment is None or deployment.application_id != app.id:
                return False
            step.status = "succeeded"
            deployment.status = "succeeded"
            deployment.url = result.deployment_url
            deployment.provider_reference = result.provider_reference
            deployment.completed_at = now
            if app.status != "deleting":
                app.status = "ready"
        elif claim.kind == "preview_cleanup":
            step.status = "succeeded"
            app.status = "deleted"
            app.resource_id = None
        elif claim.kind == "template_update":
            step.status = "succeeded"
        app.updated_at = now
        return True

    async def fail_step(
        self,
        claim: DeliveryClaim,
        error_code: str,
        now: datetime,
        retry_after_seconds: int,
        retryable: bool,
    ) -> bool:
        step, app = await self._claimed_rows(claim, now)
        if step is None or app is None:
            return False
        step.error_code = error_code
        step.claim_token = None
        step.claim_expires_at = None
        step.updated_at = now
        if claim.kind == "preview_cleanup":
            # Cleanup is a safety obligation, so continue polling with capped
            # backoff instead of reaching a terminal state after five attempts.
            step.status = "pending"
            step.next_attempt_at = now + timedelta(seconds=min(300, 2 ** min(step.attempts, 8)))
            app.status = "deleting"
            await self._enqueue_step_wakeup(step.id, step.next_attempt_at)
        elif retryable and (
            step.attempts < 5 or error_code in {"application_busy", "authorization_unavailable"}
        ):
            step.status = "pending"
            step.next_attempt_at = now + timedelta(seconds=retry_after_seconds)
            await self._enqueue_step_wakeup(step.id, step.next_attempt_at)
        else:
            step.status = "failed"
            if app.status != "deleting":
                app.status = "failed"
            if claim.kind == "deployment":
                deployment_id = step.request_payload.get("deployment_id")
                if deployment_id:
                    deployment = await self.session.get(
                        ApplicationDeploymentRow, UUID(str(deployment_id))
                    )
                    if deployment is not None:
                        deployment.status = "failed"
                        deployment.completed_at = now
        app.updated_at = now
        return True

    async def _claimed_rows(
        self, claim: DeliveryClaim, now: datetime
    ) -> tuple[ApplicationDeliveryStepRow | None, ApplicationRow | None]:
        app = await self.session.scalar(
            select(ApplicationRow)
            .where(ApplicationRow.id == claim.application_id)
            .with_for_update()
        )
        if app is None:
            return None, None
        step = await self.session.scalar(
            select(ApplicationDeliveryStepRow)
            .where(
                ApplicationDeliveryStepRow.id == claim.step_id,
                ApplicationDeliveryStepRow.application_id == claim.application_id,
                ApplicationDeliveryStepRow.status == "running",
                ApplicationDeliveryStepRow.claim_token == claim.claim_token,
                ApplicationDeliveryStepRow.claim_expires_at > now,
            )
            .with_for_update()
        )
        return (step, app) if step is not None else (None, None)
