"""SQL persistence for project registrations and the durable request ledger."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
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
from hub.infra.persistence.models.project import ProjectEnvironmentRow
from hub.infra.persistence.models.project_access import ProjectMembershipRow, ProjectRow
from hub.infra.persistence.models.resources import (
    QuotaBudget,
)


class SQLAlchemyProjectRepository(ProjectRepository):
    """Request-scoped persistence adapter for one platform capability."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_project(self, project_id: UUID) -> ProjectDetails | None:
        try:
            return await self._project_details(project_id)
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def create_project(self, project: Project) -> ProjectDetails:
        try:
            # Serialize registration by the stable identity project name, including the
            # absent-row case. The CLI has already created/validated the identity rows.
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
                {"name": project.name.value},
            )
            row = await self._session.get(ProjectRow, project.id)
            if row is None:
                by_name = await self._session.scalar(
                    select(ProjectRow).where(ProjectRow.name == project.name.value)
                )
                if by_name is not None:
                    raise PlatformRequestError(
                        "project_configuration_conflict",
                        "Project name is already registered with different identity",
                        409,
                    )
                row = ProjectRow(
                    id=project.id,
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

    async def update_project(self, project: Project) -> ProjectDetails:
        try:
            row = await self._session.get(ProjectRow, project.id, with_for_update=True)
            if row is None:
                raise PlatformRequestError("project_not_found", "Project was not found", 404)
            row.name = project.name.value
            row.owning_team_id = project.owning_team_id
            row.owning_team_name = (
                project.owning_team_name.value if project.owning_team_name else None
            )
            row.configured = True
            existing = {
                environment.name: environment
                for environment in await self._session.scalars(
                    select(ProjectEnvironmentRow).where(
                        ProjectEnvironmentRow.project_id == project.id
                    )
                )
            }
            for environment in project.environments:
                if environment.name.value not in existing:
                    self._session.add(
                        ProjectEnvironmentRow(
                            id=environment.id,
                            project_id=project.id,
                            name=environment.name.value,
                        )
                    )
            await self._session.flush()
            details = await self._project_details(project.id)
            assert details is not None
            return details
        except PlatformRequestError:
            raise
        except IntegrityError as error:
            raise PlatformRequestError(
                "project_name_conflict", "Project name is already in use", 409
            ) from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_projects(self, user_id: UUID) -> tuple[ProjectDetails, ...]:
        try:
            project_ids = await self._session.scalars(
                select(ProjectRow.id)
                .join(ProjectMembershipRow, ProjectMembershipRow.project_id == ProjectRow.id)
                .where(ProjectMembershipRow.user_id == user_id)
                .order_by(ProjectRow.name, ProjectRow.id)
            )
            results = []
            for project_id in project_ids:
                details = await self._project_details(project_id)
                if details is not None:
                    results.append(details)
            return tuple(results)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def _project_details(self, project_id: UUID) -> ProjectDetails | None:
        row = await self._session.get(ProjectRow, project_id)
        if row is None:
            return None
        environments = await self._session.scalars(
            select(ProjectEnvironmentRow)
            .where(ProjectEnvironmentRow.project_id == project_id)
            .order_by(ProjectEnvironmentRow.name, ProjectEnvironmentRow.id)
        )
        return ProjectDetails(
            row.id,
            row.name,
            row.owning_team_id,
            row.owning_team_name,
            row.configured,
            tuple(EnvironmentDetails(item.id, item.name) for item in environments),
        )
