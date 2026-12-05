"""DeliveryCommands for Developer Platform persistence."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import (
    select,
)

from devops_platform.application.applications.create_application.command import (
    ApplicationRegistration,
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
    DeliveryStepDetails,
    DeploymentDetails,
)
from devops_platform.infra.persistence.models.delivery import (
    ApplicationDeliveryIdempotencyRow,
    ApplicationDeliveryStepRow,
    ApplicationDeploymentRow,
    ApplicationRow,
)
from devops_platform.infra.persistence.models.project import (
    ProjectEnvironmentRow,
    ProjectRegistrationRow,
)

from .base import DeliveryRepositoryBase
from .mappings import _application, _deployment, _step


class DeliveryCommands(DeliveryRepositoryBase):
    """Repository methods grouped by their delivery workflow responsibility."""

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
