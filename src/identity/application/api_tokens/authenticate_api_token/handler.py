from datetime import UTC, datetime

from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.api_tokens.authenticate_api_token.result import AuthenticatedPrincipal
from identity.application.interfaces.security import TokenHasher
from identity.application.interfaces.token_operations import ApiTokenTransaction
from identity.domain.aggregates.api_token import AuthenticatedPrincipal as DomainPrincipal
from identity.domain.errors import AuthenticationRejected
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.value_objects.api_token_secret import ApiTokenSecret
from shared.mediator import QueryHandler


class AuthenticateApiTokenHandler(QueryHandler[AuthenticateApiTokenQuery]):
    def __init__(self, transaction: ApiTokenTransaction, hasher: TokenHasher) -> None:
        self.transaction = transaction
        self.hasher = hasher

    async def execute(self, query: AuthenticateApiTokenQuery) -> AuthenticatedPrincipal:
        return await self.transaction.run(
            lambda repository: authenticate_api_token(
                query, repository, self.hasher, datetime.now(UTC)
            )
        )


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
