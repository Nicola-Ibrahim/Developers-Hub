from datetime import UTC, datetime

from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.api_tokens.authenticate_api_token.result import AuthenticatedPrincipal
from identity.application.interfaces.security import TokenHasher
from identity.domain.aggregates.api_token import AuthenticatedPrincipal as DomainPrincipal
from identity.domain.errors import AuthenticationRejected
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.value_objects.api_token_secret import ApiTokenSecret
from shared.mediator import query_handler


@query_handler(AuthenticateApiTokenQuery)
class AuthenticateApiTokenHandler:
    def __init__(self, repository: ApiTokenRepository, hasher: TokenHasher) -> None:
        self.repository = repository
        self.hasher = hasher

    async def execute(self, query: AuthenticateApiTokenQuery) -> AuthenticatedPrincipal:
        return await authenticate_api_token(query, self.repository, self.hasher, datetime.now(UTC))


async def authenticate_api_token(
    query: AuthenticateApiTokenQuery,
    repository: ApiTokenRepository,
    hasher: TokenHasher,
    now: datetime,
) -> AuthenticatedPrincipal:
    token = query.token
    if token is None:
        raise AuthenticationRejected()
    secret = ApiTokenSecret(token)
    snapshot = await repository.find_token_credential(hasher.digest(secret.value))
    if snapshot is None:
        raise AuthenticationRejected()
    principal: DomainPrincipal = snapshot.authenticate(now)
    return AuthenticatedPrincipal(
        principal.user_id,
        principal.project_id,
        principal.token_id,
        principal.role,
        principal.scopes,
    )
