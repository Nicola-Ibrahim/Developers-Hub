"""Membership relationships, project roles, and administrator invariants."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from hub.domain.errors import DomainError, InvalidProjectRole, MembershipPolicyViolation


class ProjectRole(StrEnum):
    DEVELOPER = "developer"
    ADMIN = "admin"

    @classmethod
    def _missing_(cls, value: object) -> "ProjectRole":
        raise InvalidProjectRole()


@dataclass(frozen=True, slots=True)
class ProjectMembership:
    user_id: UUID
    project_id: UUID
    role: ProjectRole


@dataclass(frozen=True, slots=True)
class ProjectMembershipPolicy:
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

    def require_user_deactivation(self, *, removing_admin: bool) -> None:
        if not self.may_remove_active_admin(removing_admin=removing_admin):
            raise MembershipPolicyViolation(
                "A project must retain at least one active administrator"
            )

    def require_first_admin(self, *, active_user: bool) -> None:
        if not active_user:
            raise MembershipPolicyViolation(
                "An active user is required to bootstrap project administration."
            )
        if self.active_admin_count:
            raise MembershipPolicyViolation("Project already has an administrator.")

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
            raise MembershipPolicyViolation("Ask another project administrator to change your role")
        if not self.may_remove_active_admin(
            removing_admin=current_role is not None and current_role.value == "admin"
        ):
            raise MembershipPolicyViolation("A project must retain at least one administrator")
