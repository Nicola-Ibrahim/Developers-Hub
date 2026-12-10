from identity.application.interfaces.users import UserProfile, UserRepository
from identity.application.profile.get_profile.query import GetProfileQuery
from identity.contracts import AuthenticatedPrincipal
from identity.domain.errors import SessionAuthenticationRejected
from shared.mediator import query_handler


@query_handler(GetProfileQuery)
class GetProfileHandler:
    def __init__(self, users: UserRepository, principal: AuthenticatedPrincipal) -> None:
        self.users = users
        self.principal = principal

    async def execute(self, query: GetProfileQuery) -> UserProfile:
        profile = await self.users.get_profile(self.principal.user_id)
        if profile is None:
            raise SessionAuthenticationRejected()
        return profile
