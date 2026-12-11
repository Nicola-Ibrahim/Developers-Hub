"""Project membership persistence and scoped member projections."""

from uuid import UUID

from sqlalchemy import Select, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.projects import ProjectMembershipRepository
from hub.application.projects.list_project_members import (
    ListProjectMembersReader,
    ListProjectMembersResult,
    ProjectMemberDetails,
)
from hub.contracts import HubAccountDeactivation
from hub.domain.errors import DomainError
from hub.domain.projects.membership import ProjectMembership, ProjectMembershipPolicy, ProjectRole
from hub.infra.persistence.models.project_access import (
    ProjectMembershipRow,
    ProjectRow,
)
from identity.contracts import IdentityUserDirectory


async def _project_ids_for_member(session: AsyncSession, user_id: UUID) -> tuple[UUID, ...]:
    ids = await session.scalars(
        select(ProjectMembershipRow.project_id)
        .where(ProjectMembershipRow.user_id == user_id)
        .order_by(ProjectMembershipRow.project_id)
    )
    return tuple(ids.all())


class SQLAlchemyProjectAccessRules(HubAccountDeactivation):
    """Queries and updates enforcing project membership invariants."""

    def __init__(self, session: AsyncSession, identity_users: IdentityUserDirectory) -> None:
        self._session = session
        self._identity_users = identity_users

    async def project_membership_role(self, user_id: UUID, project_id: UUID) -> str | None:
        role: str | None = await self._session.scalar(
            self._membership_role_query(user_id, project_id)
        )
        return role

    async def lock_project_membership_role(
        self, user_id: UUID, project_id: UUID, *, shared: bool
    ) -> str | None:
        query = self._membership_role_query(user_id, project_id)
        role: str | None = await self._session.scalar(query.with_for_update(read=shared))
        return role

    @staticmethod
    def _membership_role_query(user_id: UUID, project_id: UUID) -> Select[tuple[str]]:
        return select(ProjectMembershipRow.role).where(
            ProjectMembershipRow.user_id == user_id,
            ProjectMembershipRow.project_id == project_id,
        )

    async def lock_user_project_access(
        self, user_id: UUID, additional_project_ids: tuple[UUID, ...] = ()
    ) -> tuple[UUID, ...] | None:
        """Lock the known membership scope in UUID order before user/session rows."""
        initial = await _project_ids_for_member(self._session, user_id)
        project_ids = tuple(sorted(set(initial).union(additional_project_ids)))
        if project_ids:
            locked_projects = await self._session.scalars(
                select(ProjectRow)
                .where(ProjectRow.id.in_(project_ids))
                .order_by(ProjectRow.id)
                .with_for_update()
            )
            locked_projects.all()
        current = await _project_ids_for_member(self._session, user_id)
        # A membership outside the lock set requires a fresh transaction to preserve lock order.
        if not set(current).issubset(project_ids):
            return None
        return current

    async def active_admin_count(self, project_id: UUID) -> int:
        admin_ids = tuple(
            await self._session.scalars(
                select(ProjectMembershipRow.user_id).where(
                    ProjectMembershipRow.project_id == project_id,
                    ProjectMembershipRow.role == "admin",
                )
            )
        )
        active_admins = await self._identity_users.active_user_ids(admin_ids)
        return len(active_admins)

    async def allow_user_deactivation(self, user_id: UUID) -> bool:
        project_ids = await _project_ids_for_member(self._session, user_id)
        for project_id in project_ids:
            await self._session.scalar(
                select(ProjectRow).where(ProjectRow.id == project_id).with_for_update()
            )
        current_project_ids = await _project_ids_for_member(self._session, user_id)
        if project_ids != current_project_ids:
            return False
        for project_id in project_ids:
            role = await self.project_membership_role(user_id, project_id)
            policy = ProjectMembershipPolicy(await self.active_admin_count(project_id))
            try:
                policy.require_user_deactivation(removing_admin=role == "admin")
            except DomainError:
                return False
        return True

    async def demote_user_admin_memberships(self, user_id: UUID) -> None:
        await self._session.execute(
            update(ProjectMembershipRow)
            .where(ProjectMembershipRow.user_id == user_id, ProjectMembershipRow.role == "admin")
            .values(role="developer")
        )


class SQLAlchemyProjectMembershipRepository(ProjectMembershipRepository, ListProjectMembersReader):
    def __init__(
        self,
        session: AsyncSession,
        rules: SQLAlchemyProjectAccessRules,
        identity_users: IdentityUserDirectory,
    ) -> None:
        self._session = session
        self._rules = rules
        self._identity_users = identity_users

    async def membership_state(
        self, *, user_id: UUID, project_id: UUID
    ) -> tuple[bool, ProjectRole | None, int]:
        if not await self.lock_project_membership_admin_scope(project_id):
            return False, None, 0
        active_users = await self._identity_users.active_user_ids((user_id,))
        if user_id not in active_users:
            return False, None, 0
        row = await self._session.get(
            ProjectMembershipRow, (user_id, project_id), with_for_update=True
        )
        role = ProjectRole(row.role) if row is not None else None
        return True, role, await self._rules.active_admin_count(project_id)

    async def save_membership(
        self,
        *,
        membership: ProjectMembership | None,
        user_id: UUID,
        project_id: UUID,
    ) -> None:
        row = await self._session.get(
            ProjectMembershipRow, (user_id, project_id), with_for_update=True
        )
        if membership is None:
            if row is not None:
                await self._session.delete(row)
        elif row is None:
            self._session.add(
                ProjectMembershipRow(
                    user_id=user_id,
                    project_id=project_id,
                    role=membership.role.value,
                )
            )
        else:
            row.role = membership.role.value

    async def lock_project_membership_admin_scope(self, project_id: UUID) -> bool:
        project = await self._session.scalar(
            select(ProjectRow).where(ProjectRow.id == project_id).with_for_update()
        )
        return project is not None

    async def list_project_members(self, *, project_id: UUID) -> ListProjectMembersResult:
        memberships = tuple(
            await self._session.execute(
                select(ProjectMembershipRow.user_id, ProjectMembershipRow.role).where(
                    ProjectMembershipRow.project_id == project_id
                )
            )
        )
        profiles = await self._identity_users.profiles(tuple(user_id for user_id, _ in memberships))
        roles: dict[UUID, str] = {user_id: role for user_id, role in memberships}
        return ListProjectMembersResult(
            items=tuple(
                ProjectMemberDetails(
                    user_id=profile.user_id,
                    username=profile.username,
                    role=roles[profile.user_id],
                    is_active=profile.active,
                )
                for profile in sorted(profiles, key=lambda item: item.username)
            )
        )
