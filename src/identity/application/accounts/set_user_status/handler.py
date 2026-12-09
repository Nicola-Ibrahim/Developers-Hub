from datetime import UTC, datetime

from identity.application.accounts.set_user_status.command import SetUserStatusCommand
from identity.application.shared.results import UserStatusChanged
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.policies.account_deactivation import AccountDeactivationPolicy
from shared.mediator import command_handler


@command_handler(SetUserStatusCommand)
class SetUserStatusHandler:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        project_access: IdentityProjectAccess,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.project_access = project_access

    async def execute(self, command: SetUserStatusCommand) -> UserStatusChanged:
        now = datetime.now(UTC)
        locked_project_ids = (
            await self.project_access.lock_account_projects(command.user_id)
            if not command.active
            else ()
        )
        current = await self.users.load_user_for_status_change(command.user_id)
        if current is None:
            raise IdentityValidationError("User does not exist")
        updated = current.set_active(command.active)
        if updated == current:
            return UserStatusChanged(command.user_id, updated.active, changed=False)
        if not command.active:
            facts = await self.project_access.account_deactivation_facts(command.user_id)
            AccountDeactivationPolicy().require_safe_deactivation(
                locked_project_ids=locked_project_ids,
                current_project_ids=tuple(project_id for project_id, _, _ in facts),
                membership_facts=facts,
            )
        await self.users.save_user_status(actor_id=command.actor_id, user=updated, now=now)
        if not command.active:
            await self.project_access.demote_admin_memberships(command.user_id)
            await self.sessions.revoke_user_sessions(command.user_id, now)
        return UserStatusChanged(command.user_id, updated.active, changed=True)
