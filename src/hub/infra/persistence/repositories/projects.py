"""SQLAlchemy persistence and read projections for projects."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.projects import (
    ProjectReferences,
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
from hub.infra.persistence.models.project import ProjectEnvironmentRow
from hub.infra.persistence.models.project_access import ProjectMembershipRow, ProjectRow, TeamRow
from shared.db.unit_of_work import DatabaseUnavailable


class SQLAlchemyProjectRepository(ProjectRepository, GetProjectReader, ListProjectsReader):
    """Persist and reconstruct project state on the caller-owned transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register_references(self, project_name: str, team_name: str) -> ProjectReferences:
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
        await self._session.execute(
            insert(ProjectRow)
            .values(name=project_name)
            .on_conflict_do_nothing(index_elements=[ProjectRow.name])
        )
        project = await self._session.scalar(
            select(ProjectRow).where(ProjectRow.name == project_name).with_for_update()
        )
        if project is None:
            raise DatabaseUnavailable()
        return ProjectReferences(project_id=project.id, team_id=team.id)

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
                    Environment(item.id, project_id, EnvironmentName(item.name))
                    for item in environments
                ),
                row.configured,
            )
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
            existing_names = set(
                await self._session.scalars(
                    select(ProjectEnvironmentRow.name).where(
                        ProjectEnvironmentRow.project_id == project.id
                    )
                )
            )
            self._session.add_all(
                environment
                for environment in self._environment_rows(project)
                if environment.name not in existing_names
            )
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
                    details[1].append(ProjectEnvironment(id=environment.id, name=environment.name))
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
                ProjectEnvironmentResult(id=item.id, name=item.name) for item in environments
            ),
        )
