"""Process-neutral context and cross-context provider registrations."""

from dishka import Provider, Scope, from_context, provide

from backend_settings import BackendSettings
from identity.infra.providers import IdentityTokenScopePolicy
from shared.authorization.credentials import RequestCredentials
from shared.db.providers import ExternalDatabase
from shared.db.settings import DatabaseSettings


class RuntimeContext(Provider):
    backend_settings = from_context(BackendSettings, scope=Scope.APP)
    database_settings = from_context(DatabaseSettings, scope=Scope.APP)
    database = from_context(ExternalDatabase, scope=Scope.APP)
    identity_token_scopes = from_context(IdentityTokenScopePolicy, scope=Scope.APP)

    @provide(scope=Scope.REQUEST)
    def request_credentials(self) -> RequestCredentials:
        return RequestCredentials()
