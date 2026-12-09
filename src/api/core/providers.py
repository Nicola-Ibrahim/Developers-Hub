"""HTTP-only dependencies contributed by the API process."""

from dishka import Provider, Scope, from_context, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.health.metrics import OperationalMetrics
from api.health.metrics_adapter import DatabaseOperationalMetrics
from api.settings.config import APISettings, BrowserCookiePolicy
from backend_settings import BackendSettings
from shared.authorization.credentials import RequestCredentials


class APISettingsProvider(Provider):
    api_settings = from_context(APISettings, scope=Scope.APP)


class APIProvider(Provider):
    @provide(scope=Scope.REQUEST)
    def request_credentials(self) -> RequestCredentials:
        return RequestCredentials()

    @provide(scope=Scope.APP, provides=OperationalMetrics)
    def operational_metrics(
        self,
        sessions: async_sessionmaker[AsyncSession],
        api_settings: APISettings,
        backend_settings: BackendSettings,
    ) -> DatabaseOperationalMetrics:
        return DatabaseOperationalMetrics(sessions, api_settings, backend_settings)

    @provide(scope=Scope.APP)
    def browser_cookie_policy(self, settings: APISettings) -> BrowserCookiePolicy:
        return BrowserCookiePolicy(
            secure=settings.cookie_secure,
            allowed_origins=settings.allowed_origins,
        )
