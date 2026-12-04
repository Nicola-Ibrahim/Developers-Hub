"""Persistence records owned by application generation and delivery workflows."""

import hashlib
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import (
    and_,
    func,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from devops_platform.application.applications.create_application.command import (
    ApplicationRegistration,
)
from devops_platform.application.interfaces.applications import (
    ApplicationCreationRepository,
    ApplicationReadRepository,
)
from devops_platform.application.interfaces.software_delivery import (
    ApplicationDeploymentRepository,
    ApplicationResourceAttachmentRepository,
    DeliveryRetryRepository,
    DeliveryWorkQueue,
    LocalPreviewRepository,
    PreviewWebhookRepository,
)
from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.attach_database.command import (
    ResourceAttachmentSpec,
)
from devops_platform.application.software_delivery.create_local_preview.command import (
    LocalPreviewRegistration,
)
from devops_platform.application.software_delivery.deploy_application.command import (
    DeploymentSpec,
)
from devops_platform.application.software_delivery.shared.models import (
    ApplicationDetails,
    DeliveryClaim,
    DeliveryResult,
    DeliveryStepDetails,
    DeploymentDetails,
    DeploymentStatus,
    RegisteredRepository,
    WorkloadStatus,
)
from devops_platform.domain.aggregates.application_delivery import ApplicationDelivery
from devops_platform.domain.entities.application import Application, DeliveryStep
from devops_platform.domain.errors import DomainError
from devops_platform.infra.persistence.models.delivery import (
    ApplicationDeliveryIdempotencyRow,
    ApplicationDeliveryStepRow,
    ApplicationDeploymentRow,
    ApplicationRow,
    ApplicationWebhookEventRow,
)
from devops_platform.infra.persistence.models.project import (
    ProjectEnvironmentRow,
    ProjectRegistrationRow,
)
from devops_platform.infra.persistence.models.resources import (
    Resource,
)
from shared.outbox.repository import OutboxRepository

DELIVERY_STEP_TASK = "devops_platform.applications.process_delivery_step"


# SQL repository operations share the persistence module with their table mappings.
def _application(row: ApplicationRow) -> ApplicationDetails:
    return ApplicationDetails(
        id=row.id,
        project_id=row.project_id,
        environment_id=row.environment_id,
        owner_id=row.owner_id,
        name=row.name,
        template_id=row.template_id,
        template_version=row.template_version,
        repository_url=row.repository_url,
        resource_id=row.resource_id,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        updated_at=row.updated_at,
        is_preview=row.is_preview,
        source_repository=row.source_repository,
        pull_request=row.pull_request,
        expires_at=row.expires_at,
    )


def _step(row: ApplicationDeliveryStepRow) -> DeliveryStepDetails:
    return DeliveryStepDetails(
        id=row.id,
        application_id=row.application_id,
        kind=row.kind,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        attempts=row.attempts,
        error_code=row.error_code,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _deployment(row: ApplicationDeploymentRow) -> DeploymentDetails:
    return DeploymentDetails(
        id=row.id,
        application_id=row.application_id,
        image_digest=row.image_digest,
        target_id=row.target_id,
        status=row.status,  # type: ignore[arg-type]
        url=row.url,
        created_at=row.created_at,
    )


def _domain_application(row: ApplicationRow) -> Application:
    return Application(
        id=row.id,
        project_id=row.project_id,
        environment_id=row.environment_id,
        owner_id=row.owner_id,
        name=row.name,
        template_id=row.template_id,
        template_version=row.template_version,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        updated_at=row.updated_at,
        resource_id=row.resource_id,
    )


def _domain_step(row: ApplicationDeliveryStepRow) -> DeliveryStep:
    return DeliveryStep(
        id=row.id,
        application_id=row.application_id,
        kind=row.kind,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        attempts=row.attempts,
        created_at=row.created_at,
        updated_at=row.updated_at,
        error_code=row.error_code,
    )


class SQLAlchemyApplicationDeliveryRepository(
    ApplicationCreationRepository,
    ApplicationReadRepository,
    ApplicationResourceAttachmentRepository,
    LocalPreviewRepository,
    ApplicationDeploymentRepository,
    DeliveryWorkQueue,
    PreviewWebhookRepository,
    DeliveryRetryRepository,
):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.outbox = OutboxRepository()

    async def _enqueue_step_wakeup(self, step_id: UUID, available_at: datetime) -> None:
        await self.outbox.enqueue(
            self.session,
            DELIVERY_STEP_TASK,
            {"step_id": str(step_id)},
            available_at=available_at,
        )

    async def create_application(
        self,
        access: AccessContext,
        command: ApplicationRegistration,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> tuple[ApplicationDetails, bool]:
        project = await self.session.scalar(
            select(ProjectRegistrationRow)
            .where(ProjectRegistrationRow.project_id == access.project_id)
            .with_for_update()
        )
        environment = await self.session.scalar(
            select(ProjectEnvironmentRow).where(
                ProjectEnvironmentRow.id == command.environment_id,
                ProjectEnvironmentRow.project_id == access.project_id,
            )
        )
        if project is None or environment is None or not project.configured:
            raise PlatformRequestError(
                "project_not_configured", "Project environment is not configured", 409
            )
        previous = await self._idempotency(access, "applications:create", idempotency_key)
        if previous is not None:
            if previous.request_hash != request_hash:
                raise PlatformRequestError(
                    "idempotency_conflict", "Idempotency-Key was used for a different request", 409
                )
            application = await self.session.get(ApplicationRow, previous.application_id)
            if application is None:
                raise PlatformRequestError(
                    "application_not_found", "Application was not found", 404
                )
            return _application(application), True
        row = ApplicationRow(
            id=uuid4(),
            project_id=access.project_id,
            environment_id=command.environment_id,
            owner_id=access.user_id,
            name=command.name,
            template_id=command.template_id,
            template_version=command.template_version,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.session.add(row)
        await self.session.flush()
        self.session.add(
            ApplicationDeliveryIdempotencyRow(
                user_id=access.user_id,
                project_id=access.project_id,
                route="applications:create",
                key=idempotency_key,
                request_hash=request_hash,
                application_id=row.id,
                created_at=now,
            )
        )
        step_id = uuid4()
        self.session.add(
            ApplicationDeliveryStepRow(
                id=step_id,
                application_id=row.id,
                kind="repository",
                status="pending",
                idempotency_key=f"application:{row.id}:repository",
                request_payload={},
                attempts=0,
                next_attempt_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await self._enqueue_step_wakeup(step_id, now)
        return _application(row), False

    async def create_local_preview(
        self,
        access: AccessContext,
        command: LocalPreviewRegistration,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> tuple[ApplicationDetails, bool]:
        project = await self.session.scalar(
            select(ProjectRegistrationRow)
            .where(ProjectRegistrationRow.project_id == access.project_id)
            .with_for_update()
        )
        environment = await self.session.scalar(
            select(ProjectEnvironmentRow).where(
                ProjectEnvironmentRow.id == command.environment_id,
                ProjectEnvironmentRow.project_id == access.project_id,
            )
        )
        if project is None or environment is None or not project.configured:
            raise PlatformRequestError(
                "project_not_configured", "Project environment is not configured", 409
            )
        route = "applications:local-preview"
        previous = await self._idempotency(access, route, idempotency_key)
        if previous is not None:
            if previous.request_hash != request_hash:
                raise PlatformRequestError(
                    "idempotency_conflict", "Idempotency-Key was used for a different request", 409
                )
            application = await self.session.get(ApplicationRow, previous.application_id)
            if application is None:
                raise PlatformRequestError(
                    "application_not_found", "Application was not found", 404
                )
            return _application(application), True
        row = ApplicationRow(
            id=uuid4(),
            project_id=access.project_id,
            environment_id=command.environment_id,
            owner_id=access.user_id,
            name=command.name,
            template_id="local-image",
            template_version="1.0.0",
            status="pending",
            is_preview=True,
            expires_at=now + timedelta(seconds=command.ttl_seconds),
            created_at=now,
            updated_at=now,
        )
        self.session.add(row)
        await self.session.flush()
        self.session.add(
            ApplicationDeliveryIdempotencyRow(
                user_id=access.user_id,
                project_id=access.project_id,
                route=route,
                key=idempotency_key,
                request_hash=request_hash,
                application_id=row.id,
                created_at=now,
            )
        )
        return _application(row), False

    async def list_applications(
        self,
        project_id: UUID,
        *,
        limit: int = 100,
        after: tuple[datetime, UUID] | None = None,
        status: WorkloadStatus | None = None,
        environment_id: UUID | None = None,
    ) -> tuple[ApplicationDetails, ...]:
        statement = select(ApplicationRow).where(ApplicationRow.project_id == project_id)
        if after is not None:
            updated_at, application_id = after
            statement = statement.where(
                or_(
                    ApplicationRow.updated_at < updated_at,
                    and_(
                        ApplicationRow.updated_at == updated_at, ApplicationRow.id > application_id
                    ),
                )
            )
        if status is not None:
            statement = statement.where(ApplicationRow.status == status)
        if environment_id is not None:
            statement = statement.where(ApplicationRow.environment_id == environment_id)
        rows = await self.session.scalars(
            statement.order_by(ApplicationRow.updated_at.desc(), ApplicationRow.id).limit(limit)
        )
        return tuple(_application(row) for row in rows)

    async def find_application(
        self, project_id: UUID, application_id: UUID
    ) -> ApplicationDetails | None:
        row = await self.session.scalar(
            select(ApplicationRow).where(
                ApplicationRow.id == application_id,
                ApplicationRow.project_id == project_id,
            )
        )
        return _application(row) if row is not None else None

    async def list_steps(self, application_id: UUID) -> tuple[DeliveryStepDetails, ...]:
        rows = await self.session.scalars(
            select(ApplicationDeliveryStepRow)
            .where(ApplicationDeliveryStepRow.application_id == application_id)
            .order_by(ApplicationDeliveryStepRow.created_at, ApplicationDeliveryStepRow.id)
        )
        return tuple(_step(row) for row in rows)

    async def enqueue_resource_attachment(
        self,
        access: AccessContext,
        application_id: UUID,
        command: ResourceAttachmentSpec,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> DeliveryStepDetails:
        app = await self._owned_application(access, application_id, write=True, allow_closed=True)
        previous = await self._idempotency(
            access, f"applications:{application_id}:resource", idempotency_key
        )
        if previous is not None:
            if previous.request_hash != request_hash:
                raise PlatformRequestError(
                    "idempotency_conflict", "Idempotency-Key was used for a different request", 409
                )
            row = await self.session.get(ApplicationDeliveryStepRow, previous.result_id)
            if row is None:
                raise PlatformRequestError(
                    "delivery_step_not_found", "Delivery step was not found", 404
                )
            return _step(row)
        self._require_preview_open(app, now)
        if app.is_preview and app.expires_at is not None:
            remaining_seconds = int((app.expires_at - now).total_seconds())
            if remaining_seconds <= 0:
                raise PlatformRequestError(
                    "application_closed", "Application cleanup is in progress or complete", 409
                )
            if command.ttl_seconds > remaining_seconds:
                raise PlatformRequestError(
                    "lease_exceeds_preview",
                    "Database lifetime cannot exceed the remaining preview lifetime",
                    422,
                )
        existing_resource_step = await self.session.scalar(
            select(ApplicationDeliveryStepRow.id).where(
                ApplicationDeliveryStepRow.application_id == app.id,
                ApplicationDeliveryStepRow.kind == "resource",
                ApplicationDeliveryStepRow.status.in_(("pending", "running", "succeeded")),
            )
        )
        if existing_resource_step is not None:
            raise PlatformRequestError(
                "resource_attachment_in_progress",
                "Application already has a resource attachment request",
                409,
            )
        if app.resource_id is not None:
            raise PlatformRequestError(
                "resource_already_attached", "Application already has a database", 409
            )
        row = ApplicationDeliveryStepRow(
            id=uuid4(),
            application_id=app.id,
            kind="resource",
            status="pending",
            idempotency_key=f"application:{app.id}:resource:{idempotency_key}",
            request_payload={
                "template_id": command.template_id,
                "version": command.version,
                "target_id": command.target_id,
                "size_id": command.size_id,
                "ttl_seconds": command.ttl_seconds,
            },
            attempts=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        self.session.add(row)
        await self.session.flush()
        await self._enqueue_step_wakeup(row.id, now)
        await self._record_idempotency(
            access,
            f"applications:{application_id}:resource",
            idempotency_key,
            request_hash,
            app.id,
            row.id,
            now,
        )
        return _step(row)

    async def enqueue_deployment(
        self,
        access: AccessContext,
        application_id: UUID,
        command: DeploymentSpec,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> DeploymentDetails:
        app = await self._owned_application(access, application_id, write=True, allow_closed=True)
        route = f"applications:{application_id}:deployment"
        previous = await self._idempotency(access, route, idempotency_key)
        if previous is not None:
            if previous.request_hash != request_hash:
                raise PlatformRequestError(
                    "idempotency_conflict", "Idempotency-Key was used for a different request", 409
                )
            deployment = await self.session.get(ApplicationDeploymentRow, previous.result_id)
            if deployment is None:
                raise PlatformRequestError("deployment_not_found", "Deployment was not found", 404)
            return _deployment(deployment)
        self._require_preview_open(app, now)
        deployment = ApplicationDeploymentRow(
            id=uuid4(),
            application_id=app.id,
            requested_by=access.user_id,
            image_digest=command.image_digest,
            target_id=command.target_id,
            status="pending",
            created_at=now,
        )
        self.session.add(deployment)
        await self.session.flush()
        step = ApplicationDeliveryStepRow(
            id=uuid4(),
            application_id=app.id,
            kind="deployment",
            status="pending",
            idempotency_key=f"application:{app.id}:deployment:{deployment.id}",
            request_payload={
                "deployment_id": str(deployment.id),
                "image_digest": command.image_digest,
                "target_id": command.target_id,
                "resource_id": str(app.resource_id) if app.resource_id else None,
            },
            attempts=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        self.session.add(step)
        await self._enqueue_step_wakeup(step.id, now)
        await self._record_idempotency(
            access, route, idempotency_key, request_hash, app.id, deployment.id, now
        )
        return _deployment(deployment)

    async def deployment_history(
        self,
        project_id: UUID,
        application_id: UUID,
        *,
        limit: int = 100,
        after: tuple[datetime, UUID] | None = None,
        status: DeploymentStatus | None = None,
    ) -> tuple[DeploymentDetails, ...]:
        statement = (
            select(ApplicationDeploymentRow)
            .join(ApplicationRow, ApplicationRow.id == ApplicationDeploymentRow.application_id)
            .where(
                ApplicationDeploymentRow.application_id == application_id,
                ApplicationRow.project_id == project_id,
            )
        )
        if after is not None:
            statement = statement.where(
                tuple_(ApplicationDeploymentRow.created_at, ApplicationDeploymentRow.id) < after
            )
        if status is not None:
            statement = statement.where(ApplicationDeploymentRow.status == status)
        rows = await self.session.scalars(
            statement.order_by(
                ApplicationDeploymentRow.created_at.desc(), ApplicationDeploymentRow.id.desc()
            ).limit(limit)
        )
        return tuple(_deployment(row) for row in rows)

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
                _domain_application(app), (_domain_step(row),)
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

    async def find_registered_repository(self, repository: str) -> RegisteredRepository | None:
        registrations = (
            await self.session.scalars(
                select(ProjectRegistrationRow)
                .where(
                    func.lower(ProjectRegistrationRow.repository) == repository.casefold(),
                    ProjectRegistrationRow.configured.is_(True),
                )
                .limit(2)
            )
        ).all()
        if len(registrations) != 1:
            return None
        registration = registrations[0]
        environment_id = await self.session.scalar(
            select(ProjectEnvironmentRow.id).where(
                ProjectEnvironmentRow.project_id == registration.project_id,
                ProjectEnvironmentRow.name == "preview",
            )
        )
        if environment_id is None:
            return None
        return RegisteredRepository(registration.project_id, environment_id, repository.casefold())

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
