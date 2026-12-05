"""PreviewWorkflow for Developer Platform persistence."""

import hashlib
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import (
    select,
)
from sqlalchemy.dialects.postgresql import insert

from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.infra.persistence.models.delivery import (
    ApplicationDeliveryStepRow,
    ApplicationDeploymentRow,
    ApplicationRow,
    ApplicationWebhookEventRow,
)

from .queries import DeliveryQueries


class PreviewWorkflow(DeliveryQueries):
    """Repository methods grouped by their delivery workflow responsibility."""

    async def record_webhook(
        self,
        *,
        delivery_id: str,
        payload_hash: str,
        event: str,
        repository: str,
        pull_request: int | None,
        action: str,
        now: datetime,
    ) -> bool:
        inserted = await self.session.scalar(
            insert(ApplicationWebhookEventRow)
            .values(
                delivery_id=delivery_id,
                payload_hash=payload_hash,
                event=event,
                repository=repository,
                pull_request=pull_request,
                action=action,
                accepted=False,
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=[ApplicationWebhookEventRow.delivery_id])
            .returning(ApplicationWebhookEventRow.delivery_id)
        )
        if inserted is not None:
            return True
        previous = await self.session.get(ApplicationWebhookEventRow, delivery_id)
        if previous is None or previous.payload_hash != payload_hash:
            raise PlatformRequestError(
                "webhook_replay_conflict",
                "Webhook delivery conflicts with a previously recorded event",
                409,
            )
        return False

    async def request_preview(
        self,
        *,
        project_id: UUID,
        owner_id: UUID,
        repository: str,
        pull_request: int,
        branch: str,
        head_sha: str,
        image_digest: str | None,
        template_id: str,
        template_version: str,
        ttl_seconds: int,
        now: datetime,
    ) -> UUID | None:
        registration = await self.find_registered_repository(repository)
        if registration is None or registration.project_id != project_id:
            return None
        repository = registration.canonical_repository
        environment_id = registration.environment_id
        repository_key = hashlib.sha256(repository.encode()).hexdigest()[:12]
        name = f"preview-{repository_key}-{pull_request}"
        app = await self.session.scalar(
            select(ApplicationRow)
            .where(
                ApplicationRow.project_id == project_id,
                ApplicationRow.source_repository == repository,
                ApplicationRow.pull_request == pull_request,
                ApplicationRow.is_preview.is_(True),
            )
            .with_for_update()
        )
        if app is None:
            app = ApplicationRow(
                id=uuid4(),
                project_id=project_id,
                environment_id=environment_id,
                owner_id=owner_id,
                name=name,
                template_id=template_id,
                template_version=template_version,
                status="pending",
                is_preview=True,
                source_repository=repository,
                pull_request=pull_request,
                source_branch=branch,
                source_sha=head_sha,
                expires_at=now + timedelta(seconds=ttl_seconds),
                created_at=now,
                updated_at=now,
            )
            self.session.add(app)
            await self.session.flush()
            step_id = uuid4()
            self.session.add(
                ApplicationDeliveryStepRow(
                    id=step_id,
                    application_id=app.id,
                    kind="resource",
                    status="pending",
                    idempotency_key=(
                        f"preview:{repository_key}:{pull_request}:resource:{head_sha}"
                    ),
                    request_payload={
                        "template_id": "postgres",
                        "version": "16",
                        "target_id": "local",
                        "size_id": "small",
                        "ttl_seconds": ttl_seconds,
                    },
                    attempts=0,
                    next_attempt_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            await self._enqueue_step_wakeup(step_id, now)
        else:
            if app.status == "deleting":
                raise PlatformRequestError(
                    "preview_cleanup_pending", "Retry the reopen event after cleanup finishes", 409
                )
            app.source_branch = branch
            app.source_sha = head_sha
            app.expires_at = now + timedelta(seconds=ttl_seconds)
            app.updated_at = now
            if app.status == "deleted":
                app.status = "pending"
                app.resource_id = None
                step_id = uuid4()
                self.session.add(
                    ApplicationDeliveryStepRow(
                        id=step_id,
                        application_id=app.id,
                        kind="resource",
                        status="pending",
                        idempotency_key=(
                            f"preview:{repository_key}:{pull_request}:resource:{head_sha}:{uuid4().hex}"
                        ),
                        request_payload={
                            "template_id": "postgres",
                            "version": "16",
                            "target_id": "local",
                            "size_id": "small",
                            "ttl_seconds": ttl_seconds,
                        },
                        attempts=0,
                        next_attempt_at=now,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await self._enqueue_step_wakeup(step_id, now)
        if image_digest:
            existing_step = await self.session.scalar(
                select(ApplicationDeliveryStepRow).where(
                    ApplicationDeliveryStepRow.application_id == app.id,
                    ApplicationDeliveryStepRow.kind == "deployment",
                    ApplicationDeliveryStepRow.request_payload["image_digest"].astext
                    == image_digest,
                )
            )
            if existing_step is None:
                deployment = ApplicationDeploymentRow(
                    id=uuid4(),
                    application_id=app.id,
                    requested_by=owner_id,
                    image_digest=image_digest,
                    target_id="local",
                    status="pending",
                    created_at=now,
                )
                self.session.add(deployment)
                await self.session.flush()
                step_id = uuid4()
                self.session.add(
                    ApplicationDeliveryStepRow(
                        id=step_id,
                        application_id=app.id,
                        kind="deployment",
                        status="pending",
                        idempotency_key=(
                            f"preview:{repository_key}:{pull_request}:deployment:{head_sha}"
                        ),
                        request_payload={
                            "deployment_id": str(deployment.id),
                            "image_digest": image_digest,
                            "target_id": "local",
                            "resource_id": str(app.resource_id) if app.resource_id else None,
                        },
                        attempts=0,
                        next_attempt_at=now,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await self._enqueue_step_wakeup(step_id, now)
        return app.id

    async def close_preview(self, *, repository: str, pull_request: int, now: datetime) -> int:
        apps = await self.session.scalars(
            select(ApplicationRow)
            .where(
                ApplicationRow.source_repository == repository,
                ApplicationRow.pull_request == pull_request,
                ApplicationRow.is_preview.is_(True),
                ApplicationRow.status != "deleted",
            )
            .with_for_update()
        )
        count = 0
        for app in apps:
            app.status = "deleting"
            app.updated_at = now
            # Pending work has not crossed the external-effect boundary. Prevent it
            # from starting after closure; running work remains fenced and must finish
            # or be recovered before cleanup can be claimed.
            pending = await self.session.scalars(
                select(ApplicationDeliveryStepRow).where(
                    ApplicationDeliveryStepRow.application_id == app.id,
                    ApplicationDeliveryStepRow.kind != "preview_cleanup",
                    ApplicationDeliveryStepRow.status == "pending",
                    ApplicationDeliveryStepRow.attempts == 0,
                )
            )
            for step in pending:
                step.status = "failed"
                step.error_code = "preview_closed"
                step.updated_at = now
                if step.kind == "deployment":
                    deployment_id = step.request_payload.get("deployment_id")
                    if deployment_id:
                        deployment = await self.session.get(
                            ApplicationDeploymentRow, UUID(str(deployment_id))
                        )
                        if deployment is not None:
                            deployment.status = "failed"
                            deployment.completed_at = now
            await self._queue_preview_cleanup(app, now)
            count += 1
        return count

    async def expire_previews(self, now: datetime, limit: int) -> int:
        apps = await self.session.scalars(
            select(ApplicationRow)
            .where(
                ApplicationRow.is_preview.is_(True),
                ApplicationRow.status != "deleted",
                ApplicationRow.expires_at <= now,
            )
            .with_for_update(skip_locked=True)
            .limit(limit)
        )
        count = 0
        for app in apps:
            app.status = "deleting"
            app.updated_at = now
            await self._queue_preview_cleanup(app, now)
            count += 1
        return count

    async def _queue_preview_cleanup(self, app: ApplicationRow, now: datetime) -> None:
        existing_cleanup = await self.session.scalar(
            select(ApplicationDeliveryStepRow)
            .where(
                ApplicationDeliveryStepRow.application_id == app.id,
                ApplicationDeliveryStepRow.kind == "preview_cleanup",
            )
            .order_by(ApplicationDeliveryStepRow.created_at.desc())
            .with_for_update()
        )
        deployment_steps = await self.session.scalars(
            select(ApplicationDeliveryStepRow).where(
                ApplicationDeliveryStepRow.application_id == app.id,
                ApplicationDeliveryStepRow.kind == "deployment",
            )
        )
        remove_deployments = any(
            step.status in {"succeeded", "running"} or step.attempts > 0
            for step in deployment_steps
        )
        payload = {
            "resource_id": (
                str(app.resource_id)
                if app.resource_id
                else (
                    existing_cleanup.request_payload.get("resource_id")
                    if existing_cleanup is not None
                    else None
                )
            ),
            "remove_deployments": (
                remove_deployments
                or bool(
                    existing_cleanup is not None
                    and existing_cleanup.request_payload.get("remove_deployments")
                )
            ),
        }
        if existing_cleanup is not None:
            if existing_cleanup.status in {"failed", "succeeded"}:
                existing_cleanup.status = "pending"
                existing_cleanup.next_attempt_at = now
            if existing_cleanup.status == "pending":
                existing_cleanup.request_payload = {**existing_cleanup.request_payload, **payload}
                existing_cleanup.updated_at = now
                await self._enqueue_step_wakeup(
                    existing_cleanup.id, existing_cleanup.next_attempt_at
                )
            return
        step_id = uuid4()
        self.session.add(
            ApplicationDeliveryStepRow(
                id=step_id,
                application_id=app.id,
                kind="preview_cleanup",
                status="pending",
                idempotency_key=f"application:{app.id}:preview-cleanup:{uuid4().hex}",
                request_payload=payload,
                attempts=0,
                next_attempt_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await self._enqueue_step_wakeup(step_id, now)
