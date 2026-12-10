from identity.application.profile.update_profile.command import UpdateProfileCommand
from identity.contracts import AuthenticatedPrincipal
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.records import AccountProfile
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.domain.value_objects.display_name import DisplayName
from shared.mediator import command_handler


@command_handler(UpdateProfileCommand)
class UpdateProfileHandler:
    def __init__(self, users: UserRepository, principal: AuthenticatedPrincipal) -> None:
        self.users = users
        self.principal = principal

    async def execute(self, command: UpdateProfileCommand) -> AccountProfile:
        display_name = (
            DisplayName(command.display_name).value if command.display_name is not None else None
        )
        profile = await self.users.update_profile(
            user_id=self.principal.user_id, display_name=display_name
        )
        if profile is None:
            raise SessionAuthenticationRejected()
        return profile
