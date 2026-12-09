"""Process-neutral context and cross-context provider registrations."""

from dishka import Provider, Scope, from_context

from backend_settings import BackendSettings
from shared.db.providers import ExternalDatabase
from shared.db.settings import DatabaseSettings


class RuntimeContext(Provider):
    backend_settings = from_context(BackendSettings, scope=Scope.APP)
    database_settings = from_context(DatabaseSettings, scope=Scope.APP)
    database = from_context(ExternalDatabase, scope=Scope.APP)
