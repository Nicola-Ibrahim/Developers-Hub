from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from identity.application.interfaces.users import UserProfile, UserRepository
from identity.contracts import AuthenticatedPrincipal
from identity.domain.errors import SessionAuthenticationRejected
from shared.mediator import AuthorizationMetadata, Query, query_handler


class GetProfileResult(UserProfile):
    pass


class GetProfileQuery(BaseModel, Query[GetProfileResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="identity.profile.get"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)


@query_handler(GetProfileQuery)
class GetProfileHandler:
    def __init__(self, users: UserRepository, principal: AuthenticatedPrincipal) -> None:
        self.users = users
        self.principal = principal

    async def execute(self, query: GetProfileQuery) -> GetProfileResult:
        profile = await self.users.get_profile(self.principal.user_id)
        if profile is None:
            raise SessionAuthenticationRejected()
        return GetProfileResult.model_validate(profile.model_dump())
