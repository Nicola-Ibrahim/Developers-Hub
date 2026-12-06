"""Identity infrastructure registrations for API and worker containers."""

from dataclasses import dataclass

from dishka import AsyncContainer, Provider, Scope, alias, provide

from backend_settings import BackendSettings
from identity.application.accounts.complete_password_setup.handler import (
    CompletePasswordSetupHandler,
)
from identity.application.accounts.create_user.handler import CreateUserHandler
from identity.application.accounts.set_user_status.handler import SetUserStatusHandler
from identity.application.accounts.start_password_setup.handler import StartPasswordSetupHandler
from identity.application.api_tokens.create_personal_token.handler import CreatePersonalTokenHandler
from identity.application.api_tokens.revoke_api_token.handler import RevokeApiTokenHandler
from identity.application.api_tokens.rotate_personal_token.handler import RotatePersonalTokenHandler
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.interfaces.security import PasswordHasher, TokenGenerator, TokenHasher
from identity.application.interfaces.session_tokens import SessionTokenIssuer, SessionTokenVerifier
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.infra.module import IDENTITY_HANDLER_REGISTRY, IDENTITY_REQUEST_COMMANDS_AND_QUERIES
from identity.infra.module import IdentityModule as RequestIdentityModule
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


@dataclass(frozen=True, slots=True)
class IdentityTokenScopePolicy:
    scopes: tuple[str, ...]


class IdentityProvider(Provider):
    """Register Identity services and automatically discovered handlers.

    Identity handlers and repositories resolve in the enclosing ACTION
    transaction provided by ``shared.db``.
    """

    def __init__(self) -> None:
        super().__init__()
        register_handlers(
            self,
            IDENTITY_HANDLER_REGISTRY,
            scope=Scope.REQUEST,
            commands_and_queries=IDENTITY_REQUEST_COMMANDS_AND_QUERIES,
        )
        register_handlers(
            self,
            IDENTITY_HANDLER_REGISTRY,
            scope=Scope.ACTION,
            exclude_commands_and_queries=IDENTITY_REQUEST_COMMANDS_AND_QUERIES,
            factories={
                CreatePersonalTokenHandler: self.create_personal_token_handler,
                RotatePersonalTokenHandler: self.rotate_personal_token_handler,
            },
        )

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

    @provide(scope=Scope.APP)
    def session_tokens(self, settings: BackendSettings) -> JwtSessionTokens:
        return JwtSessionTokens(settings.token_pepper.get_secret_value())

    @provide(scope=Scope.APP)
    def hasher(self, settings: BackendSettings) -> TokenHasher:
        return PepperedTokenHasher(settings.token_pepper.get_secret_value())

    create_user = provide(CreateUserHandler, scope=Scope.ACTION)
    set_user_status = provide(SetUserStatusHandler, scope=Scope.ACTION)
    start_password_setup = provide(StartPasswordSetupHandler, scope=Scope.ACTION)
    complete_password_setup = provide(CompletePasswordSetupHandler, scope=Scope.ACTION)

    @provide(scope=Scope.REQUEST, provides=IdentityModule)
    def identity_module(
        self, container: AsyncContainer, credentials: RequestCredentials
    ) -> RequestIdentityModule:
        return RequestIdentityModule(container, credentials)

    @provide(scope=Scope.REQUEST, provides=RequestAuthenticator)
    def request_authenticator(self, identity: IdentityModule) -> RequestAuthenticator:
        return IdentityRequestAuthenticator(identity)

    revoke_api_token = provide(RevokeApiTokenHandler, scope=Scope.ACTION)

    def create_personal_token_handler(
        self,
        tokens: ApiTokenRepository,
        hasher: TokenHasher,
        generator: TokenGenerator,
        scope_policy: IdentityTokenScopePolicy,
    ) -> CreatePersonalTokenHandler:
        return CreatePersonalTokenHandler(tokens, hasher, generator, scope_policy.scopes)

    def rotate_personal_token_handler(
        self,
        tokens: ApiTokenRepository,
        hasher: TokenHasher,
        generator: TokenGenerator,
        scope_policy: IdentityTokenScopePolicy,
    ) -> RotatePersonalTokenHandler:
        return RotatePersonalTokenHandler(tokens, hasher, generator, scope_policy.scopes)
