from identity.application.profile.update_profile.command import UpdateProfileCommand
from identity.contracts import AuthenticatedPrincipal
from identity.domain.interfaces.user_repository import UserProfile, UserRepository
from identity.domain.session_errors import SessionAuthenticationRejected
from shared.mediator import command_handler


@command_handler(UpdateProfileCommand)
class UpdateProfileHandler:
    def __init__(self, users: UserRepository, principal: AuthenticatedPrincipal) -> None:
        self.users = users
        self.principal = principal

    async def execute(self, command: UpdateProfileCommand) -> UserProfile:
        user = await self.users.get_for_update(self.principal.user_id)
        if user is None:
            raise SessionAuthenticationRejected()
        updated_user = user.change_display_name(command.display_name)
        await self.users.save(updated_user)
        return UserProfile(
            updated_user.id,
            updated_user.username.value,
            updated_user.display_name.value if updated_user.display_name is not None else None,
        )
