"""API dispatch sends business identifiers; the Module authorizes before handlers."""

import asyncio
from uuid import uuid4

import pytest
from dishka import Scope
from handler_registries import HUB_HANDLERS

from api.core.errors import APIError
from api.platform.catalog.routes import catalog
from hub.infra.facade import HubFacade
from shared.authorization.credentials import RequestCredentials
from shared.authorization.interfaces import RequestAuthenticator
from shared.authorization.models import AuthorizationDecision, TrustedIdentity
from shared.db.unit_of_work import SqlAlchemyUnitOfWork


class DenyAuthorization:
    async def evaluate(self, request):
        return AuthorizationDecision(False, "unit-test", "scope")


def test_denied_platform_action_does_not_dispatch(monkeypatch) -> None:
    actor_id, project_id = uuid4(), uuid4()
    resolutions = []

    class Authenticator:
        async def authenticate(self, _credentials):
            return TrustedIdentity(actor_id, project_id, "developer", ())

    class Unit:
        session = object()

        async def run(self, action, present):
            return present(await action())

    class Container:
        async def get(self, kind, **_kwargs):
            if kind is RequestAuthenticator:
                return Authenticator()
            if kind is RequestCredentials:
                return RequestCredentials("token")
            if kind is SqlAlchemyUnitOfWork:

                class Unit:
                    session = object()

                    async def run(self, action, present):
                        return present(await action())

                return Unit()
            raise AssertionError(f"request handler resolved outside ACTION scope: {kind}")

        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get_action(self, kind):
            return await self.get(kind)

    async def project_roles(_session, user_id, project_ids, **_kwargs):
        assert (user_id, project_ids) == (actor_id, (project_id,))
        return {project_id: "developer"}

    monkeypatch.setattr("hub.infra.facade.project_roles_for_operation", project_roles)
    handler = catalog.__dishka_orig_func__
    host = HubFacade(Container(), DenyAuthorization(), HUB_HANDLERS)

    async def invoke() -> None:
        with pytest.raises(APIError) as error:
            await handler(
                project_id,
                None,
                host,
            )
        assert error.value.status == 403

    asyncio.run(invoke())
    assert resolutions == []
