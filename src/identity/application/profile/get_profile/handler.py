from identity.application.profile.get_profile.query import GetProfileQuery
from identity.contracts import AuthenticatedPrincipal
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.records import AccountProfile
from identity.domain.session_errors import SessionAuthenticationRejected
from shared.mediator import query_handler


@query_handler(GetProfileQuery)
class GetProfileHandler:
    def __init__(self, users: UserRepository, principal: AuthenticatedPrincipal) -> None:
        self.users = users
        self.principal = principal

    async def execute(self, query: GetProfileQuery) -> AccountProfile:
        profile = await self.users.load_profile(self.principal.user_id)
        if profile is None:
            raise SessionAuthenticationRejected()
        return profile
