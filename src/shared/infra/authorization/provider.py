"""Process-wide OPA client lifecycle."""

from collections.abc import AsyncIterator

import httpx
from dishka import Provider, Scope, provide

from backend_settings import BackendSettings
from shared.authorization.interfaces import AuthorizationDecisionPort
from shared.infra.authorization.opa_client import OpaAuthorizationClient


class AuthorizationProvider(Provider):
    def __init__(self) -> None:
        super().__init__(scope=Scope.APP)

    @provide(provides=AuthorizationDecisionPort)
    async def opa_client(self, settings: BackendSettings) -> AsyncIterator[OpaAuthorizationClient]:
        async with httpx.AsyncClient(trust_env=False) as client:
            yield OpaAuthorizationClient(settings.opa_url, client)
