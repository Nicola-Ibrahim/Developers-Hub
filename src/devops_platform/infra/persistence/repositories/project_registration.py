"""SQL persistence for project registrations and the durable request ledger."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from devops_platform.application.interfaces.projects import ProjectRegistrationRepository
from devops_platform.application.projects.result import (
    EnvironmentDetails,
    ProjectRegistrationDetails,
)
from devops_platform.application.shared.errors import (
    PlatformRequestError,
    ledger_unavailable,
)
from devops_platform.domain.value_objects.project_registration import ProjectRegistration
from devops_platform.infra.persistence.models.project import (
    ProjectEnvironmentRow,
    ProjectRegistrationRow,
)
from devops_platform.infra.persistence.models.resources import (
    QuotaBudget,
)


class SQLAlchemyProjectRegistrationRepository(ProjectRegistrationRepository):
    """Request-scoped persistence adapter for one platform capability."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_project(self, project_id: UUID) -> ProjectRegistrationDetails | None:
        try:
            return await self._project_details(project_id)
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def register_project(
        self, registration: ProjectRegistration, project_id: UUID, team_id: UUID
    ) -> ProjectRegistrationDetails:
        try:
            # Serialize registration by the stable identity project name, including the
            # absent-row case. The CLI has already created/validated the identity rows.
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
                {"name": registration.name.value},
            )
            row = await self._session.get(ProjectRegistrationRow, project_id)
            if row is None:
                by_name = await self._session.scalar(
                    select(ProjectRegistrationRow).where(
                        ProjectRegistrationRow.name == registration.name.value
                    )
                )
                if by_name is not None:
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project name is already registered with different identity",
                        409,
                    )
                row = ProjectRegistrationRow(
                    project_id=project_id,
                    name=registration.name.value,
                    owning_team_id=team_id,
                    owning_team_name=registration.owning_team.value,
                    repository=registration.repository.value,
                    configured=True,
                )
                self._session.add(row)
            elif row.configured:
                if (
                    row.name != registration.name.value
                    or row.owning_team_id != team_id
                    or row.owning_team_name != registration.owning_team.value
                    or row.repository != registration.repository.value
                ):
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project is already registered with different configuration",
                        409,
                    )
                existing_names = set(
                    await self._session.scalars(
                        select(ProjectEnvironmentRow.name).where(
                            ProjectEnvironmentRow.project_id == project_id
                        )
                    )
                )
                configured_names = {environment.value for environment in registration.environments}
                if existing_names != configured_names:
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project is already registered with different environments",
                        409,
                    )
            else:
                row.name = registration.name.value
                row.owning_team_id = team_id
                row.owning_team_name = registration.owning_team.value
                row.repository = registration.repository.value
                row.configured = True

            await self._session.flush()
            for environment in registration.environments:
                name = environment.value
                existing = await self._session.scalar(
                    select(ProjectEnvironmentRow).where(
                        ProjectEnvironmentRow.project_id == project_id,
                        ProjectEnvironmentRow.name == name,
                    )
                )
                if existing is None:
                    self._session.add(ProjectEnvironmentRow(project_id=project_id, name=name))

            project_budget = await self._session.get(QuotaBudget, ("project", str(project_id)))
            if project_budget is None:
                self._session.add(
                    QuotaBudget(
                        scope="project",
                        scope_id=str(project_id),
                        max_resources=3,
                        max_cpu_millis=2000,
                        max_memory_bytes=2147483648,
                        max_storage_bytes=5368709120,
                    )
                )
            await self._session.flush()
            details = await self._project_details(project_id)
            assert details is not None
            return details
        except PlatformRequestError:
            raise
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def _project_details(self, project_id: UUID) -> ProjectRegistrationDetails | None:
        row = await self._session.get(ProjectRegistrationRow, project_id)
        if row is None:
            return None
        environments = await self._session.scalars(
            select(ProjectEnvironmentRow)
            .where(ProjectEnvironmentRow.project_id == project_id)
            .order_by(ProjectEnvironmentRow.name, ProjectEnvironmentRow.id)
        )
        return ProjectRegistrationDetails(
            row.project_id,
            row.name,
            row.owning_team_id,
            row.owning_team_name,
            row.repository,
            row.configured,
            tuple(EnvironmentDetails(item.id, item.name) for item in environments),
        )
