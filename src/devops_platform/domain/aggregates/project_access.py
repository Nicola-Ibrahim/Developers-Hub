"""Project access rules shared by membership and account lifecycle workflows."""

from dataclasses import dataclass
from uuid import UUID

from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.project_role import ProjectRole


@dataclass(frozen=True, slots=True)
class ProjectAccess:
    """Project access decisions made from membership and account facts."""

    active_admin_count: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.active_admin_count, bool)
            or not isinstance(self.active_admin_count, int)
            or self.active_admin_count < 0
        ):
            raise DomainError("Active administrator count must be a non-negative integer.")

    def may_remove_active_admin(self, *, removing_admin: bool) -> bool:
        return not removing_admin or self.active_admin_count > 1

    def require_membership_change(
        self,
        *,
        actor_id: UUID,
        member_id: UUID,
        current_role: ProjectRole | None,
        role: ProjectRole | None,
    ) -> None:
        if role is not None and role.value == "admin":
            return
        if actor_id == member_id:
            raise DomainError("Ask another project administrator to change your role")
        if not self.may_remove_active_admin(
            removing_admin=current_role is not None and current_role.value == "admin"
        ):
            raise DomainError("A project must retain at least one administrator")
