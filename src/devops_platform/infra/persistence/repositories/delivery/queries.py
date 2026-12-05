"""DeliveryQueries for Developer Platform persistence."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    and_,
    func,
    or_,
    select,
    tuple_,
)

from devops_platform.application.software_delivery.shared.models import (
    ApplicationDetails,
    DeliveryStepDetails,
    DeploymentDetails,
    DeploymentStatus,
    RegisteredRepository,
    WorkloadStatus,
)
from devops_platform.infra.persistence.models.delivery import (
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


class DeliveryQueries(DeliveryRepositoryBase):
    """Repository methods grouped by their delivery workflow responsibility."""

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
