"""Identity policy for disabling an account that administers projects."""

from dataclasses import dataclass
from uuid import UUID

from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class AccountDeactivationPolicy:
    """Require every affected project to retain an active administrator."""

    def require_safe_deactivation(
        self,
        *,
        locked_project_ids: tuple[UUID, ...],
        current_project_ids: tuple[UUID, ...],
        membership_facts: tuple[tuple[UUID, str, int], ...],
    ) -> None:
        if locked_project_ids != current_project_ids:
            raise IdentityValidationError(
                "Project membership changed concurrently; retry account deactivation"
            )
        for _project_id, role, active_admin_count in membership_facts:
            if role == "admin" and active_admin_count <= 1:
                raise IdentityValidationError(
                    "A project must retain at least one active administrator"
                )
