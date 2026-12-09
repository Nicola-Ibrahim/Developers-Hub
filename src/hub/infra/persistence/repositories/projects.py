"""SQLAlchemy persistence and read projections for projects."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.projects import ProjectRepository
from hub.application.projects.result import EnvironmentDetails, ProjectDetails
from hub.application.shared.errors import ledger_unavailable
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project
from hub.domain.projects.project_identifier import ProjectIdentifier
from hub.infra.persistence.models.project import ProjectEnvironmentRow
from hub.infra.persistence.models.project_access import ProjectMembershipRow, ProjectRow


class SQLAlchemyProjectRepository(ProjectRepository):
    """Persist and reconstruct project state on the caller-owned transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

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
                ProjectIdentifier(row.name),
                row.owning_team_id,
                ProjectIdentifier(row.owning_team_name) if row.owning_team_name else None,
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

    async def save(self, project: Project) -> None:
        try:
            row = await self._session.get(ProjectRow, project.id, with_for_update=True)
            if row is None:
                await self.add(project)
                return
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
        except IntegrityError as error:
            raise ledger_unavailable() from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def get_project(self, project_id: UUID) -> ProjectDetails | None:
        try:
            return await self._project_details(project_id)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_projects(self, user_id: UUID) -> tuple[ProjectDetails, ...]:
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
            grouped: dict[UUID, tuple[ProjectRow, list[EnvironmentDetails]]] = {}
            for project, environment in rows:
                details = grouped.setdefault(project.id, (project, []))
                if environment is not None:
                    details[1].append(EnvironmentDetails(environment.id, environment.name))
            return tuple(
                ProjectDetails(
                    project.id,
                    project.name,
                    project.owning_team_id,
                    project.owning_team_name,
                    project.configured,
                    tuple(environments),
                )
                for project, environments in grouped.values()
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
