"""Identity bounded-context Dishka module."""

from dishka import AsyncContainer, Provider, Scope, alias, from_context, provide

from backend_settings import BackendSettings
from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.application.interfaces.facade import IdentityFacade as IdentityFacadeContract
from identity.application.interfaces.security import PasswordHasher, TokenGenerator, TokenHasher
from identity.application.interfaces.session_tokens import SessionTokenIssuer, SessionTokenVerifier
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.infra.facade import IdentityFacade
from identity.infra.persistence.repositories.api_tokens import SQLAlchemyApiTokenRepository
from identity.infra.persistence.repositories.sessions import SQLAlchemySessionRepository
from identity.infra.persistence.repositories.users import SQLAlchemyUserRepository
from identity.infra.request_authenticator import IdentityRequestAuthenticator
from identity.infra.security.jwt import JwtSessionTokens
from identity.infra.security.opaque_secrets import PepperedTokenHasher, SecureTokenGenerator
from identity.infra.security.passwords import Argon2idPasswordHasher
from shared.authorization.credentials import RequestCredentials
from shared.authorization.interfaces import RequestAuthenticator
from shared.infra.dispatch import register_handlers
from shared.mediator import HandlerRegistry


class IdentityModule(Provider):
    """Register Identity services and decorated application handlers.

    Identity handlers and repositories resolve in the enclosing ACTION
    transaction provided by ``shared.db``.
    """

    def __init__(self, registry: HandlerRegistry) -> None:
        super().__init__(scope=Scope.ACTION)
        self._registry = registry
        register_handlers(self, registry)

    session_token_issuer = alias(JwtSessionTokens, provides=SessionTokenIssuer)
    session_token_verifier = alias(JwtSessionTokens, provides=SessionTokenVerifier)
    password_hasher = provide(Argon2idPasswordHasher, provides=PasswordHasher, scope=Scope.APP)
    token_generator = provide(SecureTokenGenerator, provides=TokenGenerator, scope=Scope.APP)
    tokens = provide(
        SQLAlchemyApiTokenRepository,
        provides=ApiTokenRepository,
        scope=Scope.ACTION,
    )
    user_repository = provide(
        SQLAlchemyUserRepository,
        provides=UserRepository,
        scope=Scope.ACTION,
    )
    session_repository = provide(
        SQLAlchemySessionRepository,
        provides=SessionRepository,
        scope=Scope.ACTION,
    )
    personal_token_policy = from_context(PersonalTokenPolicy, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def session_tokens(self, settings: BackendSettings) -> JwtSessionTokens:
        return JwtSessionTokens(settings.token_pepper.get_secret_value())

    @provide(scope=Scope.APP)
    def hasher(self, settings: BackendSettings) -> TokenHasher:
        return PepperedTokenHasher(settings.token_pepper.get_secret_value())

    @provide(scope=Scope.REQUEST, provides=IdentityFacadeContract)
    def facade(self, container: AsyncContainer, credentials: RequestCredentials) -> IdentityFacade:
        return IdentityFacade(container, credentials, self._registry)

    request_authenticator = provide(
        IdentityRequestAuthenticator,
        provides=RequestAuthenticator,
        scope=Scope.REQUEST,
    )
