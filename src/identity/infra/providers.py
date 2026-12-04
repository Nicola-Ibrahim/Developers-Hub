"""Identity infrastructure registrations for API and worker containers."""

from dataclasses import dataclass

from dishka import AsyncContainer, Provider, Scope, alias, provide
from sqlalchemy.ext.asyncio import AsyncSession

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
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.infra.module import IDENTITY_HANDLER_REGISTRY, IDENTITY_REQUEST_MESSAGES
from identity.infra.module import IdentityModule as RequestIdentityModule
from identity.infra.persistence.repositories.api_tokens import SQLAlchemyApiTokenRepository
from identity.infra.persistence.repositories.sessions import SQLAlchemySessionRepository
from identity.infra.persistence.repositories.users import SQLAlchemyUserRepository
from identity.infra.security.jwt import JwtSessionTokens
from identity.infra.security.opaque_secrets import PepperedTokenHasher, SecureTokenGenerator
from identity.infra.security.passwords import Argon2idPasswordHasher
from shared.authorization.credentials import RequestCredentials
from shared.infra.dispatch import register_handlers


@dataclass(frozen=True, slots=True)
class IdentityTokenScopePolicy:
    scopes: tuple[str, ...]


class IdentityProvider(Provider):
    """Register Identity services and automatically discovered handlers.

    Credential-verification and setup handlers remain REQUEST-scoped because
    their transaction adapters own their database transactions. Ordinary
    Identity handlers and repositories resolve inside the enclosing ACTION
    transaction provided by ``shared.db``.
    """

    def __init__(self) -> None:
        super().__init__()
        register_handlers(
            self,
            IDENTITY_HANDLER_REGISTRY,
            scope=Scope.REQUEST,
            messages=IDENTITY_REQUEST_MESSAGES,
        )
        register_handlers(
            self,
            IDENTITY_HANDLER_REGISTRY,
            scope=Scope.ACTION,
            exclude_messages=IDENTITY_REQUEST_MESSAGES,
            factories={
                CreatePersonalTokenHandler: self.create_personal_token_handler,
                RotatePersonalTokenHandler: self.rotate_personal_token_handler,
            },
        )

    session_token_issuer = alias(JwtSessionTokens, provides=SessionTokenIssuer)
    password_hasher = provide(Argon2idPasswordHasher, provides=PasswordHasher, scope=Scope.APP)
    tokens = provide(
        SQLAlchemyApiTokenRepository,
        provides=ApiTokenRepository,
        scope=Scope.ACTION,
    )

    @provide(scope=Scope.APP)
    def session_tokens(self, settings: BackendSettings) -> JwtSessionTokens:
        return JwtSessionTokens(settings.token_pepper.get_secret_value())

    @provide(scope=Scope.APP)
    def session_token_verifier(self, tokens: JwtSessionTokens) -> SessionTokenVerifier:
        return tokens

    @provide(scope=Scope.APP)
    def hasher(self, settings: BackendSettings) -> TokenHasher:
        return PepperedTokenHasher(settings.token_pepper.get_secret_value())

    @provide(scope=Scope.APP)
    def generator(self) -> TokenGenerator:
        return SecureTokenGenerator()

    create_user = provide(CreateUserHandler, scope=Scope.REQUEST)
    set_user_status = provide(SetUserStatusHandler, scope=Scope.REQUEST)
    start_password_setup = provide(StartPasswordSetupHandler, scope=Scope.REQUEST)
    complete_password_setup = provide(CompletePasswordSetupHandler, scope=Scope.REQUEST)

    @provide(scope=Scope.REQUEST, provides=IdentityModule)
    def identity_module(
        self, container: AsyncContainer, credentials: RequestCredentials
    ) -> RequestIdentityModule:
        return RequestIdentityModule(container, credentials)

    revoke_api_token = provide(RevokeApiTokenHandler, scope=Scope.REQUEST)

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

    @provide(scope=Scope.ACTION)
    def user_repository(
        self, session: AsyncSession, project_access: IdentityProjectAccess
    ) -> UserRepository:
        return SQLAlchemyUserRepository(session, project_access)

    @provide(scope=Scope.ACTION, provides=SessionRepository)
    def session_repository(
        self,
        session: AsyncSession,
        users: UserRepository,
        project_access: IdentityProjectAccess,
    ) -> SessionRepository:
        return SQLAlchemySessionRepository(session, users, project_access)
