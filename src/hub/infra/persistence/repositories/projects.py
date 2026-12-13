"""SQLAlchemy persistence and read projections for projects."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.projects import (
    ProjectRepository,
)
from hub.application.projects.get_project import (
    GetProjectReader,
    GetProjectResult,
    ProjectEnvironmentResult,
)
from hub.application.projects.list_projects import (
    ListProjectsReader,
    ListProjectsResult,
    ProjectEnvironment,
    ProjectSummary,
)
from hub.application.shared.errors import ledger_unavailable
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.infra.persistence.models.project import (
    ProjectEnvironmentRow,
    ProjectMembershipRow,
    ProjectRow,
    TeamRow,
)
from shared.db.unit_of_work import DatabaseUnavailable


class SQLAlchemyProjectRepository(ProjectRepository, GetProjectReader, ListProjectsReader):
    """Persist and reconstruct project state on the caller-owned transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_registration(self, project_name: str) -> None:
        """Serialize creation for the globally unique project name in this transaction."""
        await self._session.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(project_name, 0)))
        )

    async def ensure_team(self, team_name: str) -> UUID:
        await self._session.execute(
            insert(TeamRow)
            .values(name=team_name)
            .on_conflict_do_nothing(index_elements=[TeamRow.name])
        )
        team = await self._session.scalar(
            select(TeamRow).where(TeamRow.name == team_name).with_for_update()
        )
        if team is None:
            raise DatabaseUnavailable()
        return team.id

    async def get(self, project_id: UUID) -> Project | None:
        try:
            row = await self._session.get(ProjectRow, project_id)
            if row is None:
                return None
            environments = await self._session.scalars(
                select(ProjectEnvironmentRow)
                .where(ProjectEnvironmentRow.project_id == project_id)
                .order_by(ProjectEnvironmentRow.name, ProjectEnvironmentRow.id)
            )
            return Project(
                row.id,
                ProjectName(row.name),
                row.owning_team_id,
                TeamName(row.owning_team_name) if row.owning_team_name else None,
                tuple(
                    Environment(
                        item.id,
                        project_id,
                        EnvironmentName(item.name),
                        item.maximum_lifetime_seconds,
                    )
                    for item in environments
                ),
                row.configured,
            )
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def get_by_name(self, project_name: str) -> Project | None:
        try:
            row = await self._session.scalar(
                select(ProjectRow).where(ProjectRow.name == project_name).with_for_update()
            )
            return None if row is None else await self.get(row.id)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def add(self, project: Project) -> None:
        try:
            self._session.add(self._project_row(project))
            self._session.add_all(self._environment_rows(project))
            await self._session.flush()
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def save(self, project: Project) -> bool:
        try:
            row = await self._session.get(ProjectRow, project.id, with_for_update=True)
            if row is None:
                return False
            row.name = project.name.value
            row.owning_team_id = project.owning_team_id
            row.owning_team_name = (
                project.owning_team_name.value if project.owning_team_name else None
            )
            row.configured = project.configured
            existing_environments = tuple(
                await self._session.scalars(
                    select(ProjectEnvironmentRow)
                    .where(ProjectEnvironmentRow.project_id == project.id)
                    .with_for_update()
                )
            )
            existing_by_id = {item.id: item for item in existing_environments}
            desired_ids = {environment.id for environment in project.environments}
            for environment in project.environments:
                existing = existing_by_id.get(environment.id)
                if existing is None:
                    self._session.add(
                        ProjectEnvironmentRow(
                            id=environment.id,
                            project_id=project.id,
                            name=environment.name.value,
                            maximum_lifetime_seconds=environment.maximum_lifetime_seconds,
                        )
                    )
                else:
                    existing.name = environment.name.value
                    existing.maximum_lifetime_seconds = environment.maximum_lifetime_seconds
            for existing in existing_environments:
                if existing.id not in desired_ids:
                    await self._session.delete(existing)
            await self._session.flush()
            return True
        except IntegrityError as error:
            raise ledger_unavailable() from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def get_project(self, project_id: UUID) -> GetProjectResult | None:
        try:
            return await self._project_details(project_id)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_projects(self, user_id: UUID) -> ListProjectsResult:
        try:
            rows = await self._session.execute(
                select(ProjectRow, ProjectEnvironmentRow)
                .join(ProjectMembershipRow, ProjectMembershipRow.project_id == ProjectRow.id)
                .outerjoin(
                    ProjectEnvironmentRow,
                    ProjectEnvironmentRow.project_id == ProjectRow.id,
                )
                .where(ProjectMembershipRow.user_id == user_id)
                .order_by(
                    ProjectRow.name,
                    ProjectRow.id,
                    ProjectEnvironmentRow.name,
                    ProjectEnvironmentRow.id,
                )
            )
            grouped: dict[UUID, tuple[ProjectRow, list[ProjectEnvironment]]] = {}
            for project, environment in rows:
                details = grouped.setdefault(project.id, (project, []))
                if environment is not None:
                    details[1].append(
                        ProjectEnvironment(
                            id=environment.id,
                            name=environment.name,
                            maximum_lifetime_seconds=environment.maximum_lifetime_seconds,
                        )
                    )
            return ListProjectsResult(
                items=tuple(
                    ProjectSummary(
                        project_id=project.id,
                        name=project.name,
                        owning_team_id=project.owning_team_id,
                        owning_team_name=project.owning_team_name,
                        configured=project.configured,
                        environments=tuple(environments),
                    )
                    for project, environments in grouped.values()
                )
            )
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    @staticmethod
    def _project_row(project: Project) -> ProjectRow:
        return ProjectRow(
            id=project.id,
            name=project.name.value,
            owning_team_id=project.owning_team_id,
            owning_team_name=(project.owning_team_name.value if project.owning_team_name else None),
            configured=project.configured,
        )

    @staticmethod
    def _environment_rows(project: Project) -> list[ProjectEnvironmentRow]:
        return [
            ProjectEnvironmentRow(
                id=environment.id,
                project_id=project.id,
                name=environment.name.value,
                maximum_lifetime_seconds=environment.maximum_lifetime_seconds,
            )
            for environment in project.environments
        ]

    async def _project_details(self, project_id: UUID) -> GetProjectResult | None:
        row = await self._session.get(ProjectRow, project_id)
        if row is None:
            return None
        environments = await self._session.scalars(
            select(ProjectEnvironmentRow)
            .where(ProjectEnvironmentRow.project_id == project_id)
            .order_by(ProjectEnvironmentRow.name, ProjectEnvironmentRow.id)
        )
        return GetProjectResult(
            project_id=row.id,
            name=row.name,
            owning_team_id=row.owning_team_id,
            owning_team_name=row.owning_team_name,
            configured=row.configured,
            environments=tuple(
                ProjectEnvironmentResult(
                    id=item.id,
                    name=item.name,
                    maximum_lifetime_seconds=item.maximum_lifetime_seconds,
                )
                for item in environments
            ),
        )
