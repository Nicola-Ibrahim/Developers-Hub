"""SQL persistence for project registrations and the durable request ledger."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.result import (
    EnvironmentDetails,
    ProjectDetails,
)
from hub.application.shared.errors import (
    PlatformRequestError,
    ledger_unavailable,
)
from hub.domain.projects.project import Project
from hub.infra.persistence.models.project import (
    PlatformProjectRow,
    ProjectEnvironmentRow,
)
from hub.infra.persistence.models.resources import (
    QuotaBudget,
)


class SQLAlchemyProjectRepository(ProjectRepository):
    """Request-scoped persistence adapter for one platform capability."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_project(self, project_id: UUID) -> ProjectDetails | None:
        try:
            return await self._project_details(project_id)
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def register_project(self, project: Project) -> ProjectDetails:
        try:
            # Serialize registration by the stable identity project name, including the
            # absent-row case. The CLI has already created/validated the identity rows.
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
                {"name": project.name.value},
            )
            row = await self._session.get(PlatformProjectRow, project.id)
            if row is None:
                by_name = await self._session.scalar(
                    select(PlatformProjectRow).where(PlatformProjectRow.name == project.name.value)
                )
                if by_name is not None:
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project name is already registered with different identity",
                        409,
                    )
                row = PlatformProjectRow(
                    project_id=project.id,
                    name=project.name.value,
                    owning_team_id=project.owning_team_id,
                    owning_team_name=(
                        project.owning_team_name.value if project.owning_team_name else None
                    ),
                    configured=True,
                )
                self._session.add(row)
            elif row.configured:
                if (
                    row.name != project.name.value
                    or row.owning_team_id != project.owning_team_id
                    or row.owning_team_name
                    != (project.owning_team_name.value if project.owning_team_name else None)
                ):
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project is already registered with different configuration",
                        409,
                    )
                existing_names = set(
                    await self._session.scalars(
                        select(ProjectEnvironmentRow.name).where(
                            ProjectEnvironmentRow.project_id == project.id
                        )
                    )
                )
                configured_names = {environment.name.value for environment in project.environments}
                if existing_names != configured_names:
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project is already registered with different environments",
                        409,
                    )
            else:
                row.name = project.name.value
                row.owning_team_id = project.owning_team_id
                row.owning_team_name = (
                    project.owning_team_name.value if project.owning_team_name else None
                )
                row.configured = True

            await self._session.flush()
            for environment in project.environments:
                name = environment.name.value
                existing = await self._session.scalar(
                    select(ProjectEnvironmentRow).where(
                        ProjectEnvironmentRow.project_id == project.id,
                        ProjectEnvironmentRow.name == name,
                    )
                )
                if existing is None:
                    self._session.add(
                        ProjectEnvironmentRow(id=environment.id, project_id=project.id, name=name)
                    )

            project_budget = await self._session.get(QuotaBudget, ("project", str(project.id)))
            if project_budget is None:
                self._session.add(
                    QuotaBudget(
                        scope="project",
                        scope_id=str(project.id),
                        max_resources=3,
                        max_cpu_millis=2000,
                        max_memory_bytes=2147483648,
                        max_storage_bytes=5368709120,
                    )
                )
            await self._session.flush()
            details = await self._project_details(project.id)
            assert details is not None
            return details
        except PlatformRequestError:
            raise
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def _project_details(self, project_id: UUID) -> ProjectDetails | None:
        row = await self._session.get(PlatformProjectRow, project_id)
        if row is None:
            return None
        environments = await self._session.scalars(
            select(ProjectEnvironmentRow)
            .where(ProjectEnvironmentRow.project_id == project_id)
            .order_by(ProjectEnvironmentRow.name, ProjectEnvironmentRow.id)
        )
        return ProjectDetails(
            row.project_id,
            row.name,
            row.owning_team_id,
            row.owning_team_name,
            row.configured,
            tuple(EnvironmentDetails(item.id, item.name) for item in environments),
        )
