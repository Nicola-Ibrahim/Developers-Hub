"""Hub Module authorization uses authenticated credentials and locked project facts."""

import asyncio
from uuid import uuid4

from dishka import Scope
from handler_registries import HUB_HANDLERS

from hub.application.resource_management.get_resource.handler import ReadResourceHandler
from hub.application.resource_management.get_resource.query import GetResourceQuery
from hub.application.shared.errors import CatalogForbidden
from hub.infra.facade import HubFacade
from shared.authorization.credentials import RequestCredentials
from shared.authorization.interfaces import RequestAuthenticator
from shared.authorization.models import AuthorizationDecision, TrustedIdentity
from shared.db.unit_of_work import SqlAlchemyUnitOfWork


class Authorizer:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed
        self.requests = []

    async def evaluate(self, request):
        self.requests.append(request)
        return AuthorizationDecision(self.allowed, "unit-test")


def test_opa_denial_prevents_handler_dispatch(monkeypatch) -> None:
    project_id, user_id = uuid4(), uuid4()
    resolved = []

    class Session:
        pass

    class Unit:
        session = Session()

        async def run(self, action, present):
            try:
                value = await action()
            except Exception:
                resolved.append("rollback")
                raise
            resolved.append("commit")
            return present(value)

    class Authenticator:
        async def authenticate(self, _credentials):
            return TrustedIdentity(user_id, project_id, "admin", ("resources:read",))

    class Container:
        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, kind, **_kwargs):
            if kind is RequestAuthenticator:
                return Authenticator()
            if kind is RequestCredentials:
                return RequestCredentials("token")
            if kind is SqlAlchemyUnitOfWork:
                return Unit()
            if kind is ReadResourceHandler:

                class Handler:
                    async def execute(self, command_or_query):
                        resolved.append("handler")
                        return command_or_query

                return Handler()
            raise AssertionError(f"unexpected resolution: {kind}")

    async def roles(_session, actor_id, project_ids, **_kwargs):
        assert (actor_id, project_ids) == (user_id, (project_id,))
        return {project_id: "developer"}

    async def ownership(_session, _message, _project_id, facts):
        return facts

    monkeypatch.setattr("hub.infra.facade.project_roles_for_operation", roles)
    monkeypatch.setattr("hub.infra.facade.trusted_ownership_facts", ownership)
    authorizer = Authorizer(False)
    module = HubFacade(Container(), authorizer, HUB_HANDLERS)
    result = asyncio.run(module.query(GetResourceQuery(resource_id=uuid4())))

    assert result.is_fail and isinstance(result.failure.error, CatalogForbidden)
    assert authorizer.requests[0].subject_id == user_id
    assert authorizer.requests[0].role == "developer"
    assert resolved == ["rollback"]


def test_opa_receives_facts_from_credentials_and_locked_membership(monkeypatch) -> None:
    project_id, user_id, resource_id = uuid4(), uuid4(), uuid4()

    class Session:
        pass

    class Unit:
        session = Session()

        async def run(self, action, present):
            return present(await action())

    class Authenticator:
        async def authenticate(self, _credentials):
            return TrustedIdentity(user_id, project_id, "admin", ("resources:read",))

    class Handler:
        async def execute(self, command_or_query):
            return command_or_query

    class Container:
        async def get(self, kind, **_kwargs):
            if kind is RequestAuthenticator:
                return Authenticator()
            if kind is RequestCredentials:
                return RequestCredentials("token")
            if kind is SqlAlchemyUnitOfWork:
                return Unit()
            if kind is ReadResourceHandler:
                return Handler()
            raise AssertionError(kind)

        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    async def roles(_session, _actor, _projects, **_kwargs):
        return {project_id: "developer"}

    async def ownership(_session, _message, _project_id, facts):
        from dataclasses import replace

        return replace(facts, owner_id=user_id, target_exists=True)

    monkeypatch.setattr("hub.infra.facade.project_roles_for_operation", roles)
    monkeypatch.setattr("hub.infra.facade.trusted_ownership_facts", ownership)
    authorizer = Authorizer(True)
    result = asyncio.run(
        HubFacade(Container(), authorizer, HUB_HANDLERS).query(
            GetResourceQuery(resource_id=resource_id)
        )
    )

    assert result.is_ok
    assert result.value.actor_id == user_id
    assert result.value.project_id == project_id
    facts = authorizer.requests[0]
    assert facts.subject_id == user_id
    assert facts.project_id == project_id
    assert facts.role == "developer"
    assert facts.scopes == ("resources:read",)
    assert facts.owner_id == user_id
