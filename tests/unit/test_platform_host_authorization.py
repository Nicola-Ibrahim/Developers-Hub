"""Platform refreshes the authenticated caller role before authorization and dispatch."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from dishka import Scope

from devops_platform.application.resource_management.get_resource.handler import (
    ReadResourceHandler,
)
from devops_platform.application.resource_management.get_resource.query import (
    ReadResource,
)
from devops_platform.application.shared.dto import BrowserTargetAccess
from devops_platform.application.shared.errors import CatalogForbidden
from devops_platform.authorization import ALL_SCOPES
from devops_platform.domain.value_objects.access_context import AccessContext
from devops_platform.infra.module import DeveloperPlatformModule
from shared.authorization.models import AuthorizationDecision
from shared.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork


class Authorizer:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed
        self.requests = []

    async def evaluate(self, request):
        self.requests.append(request)
        return AuthorizationDecision(self.allowed)


def test_http_host_rechecks_trusted_access_and_rolls_back_denial(monkeypatch) -> None:
    project_id = uuid4()
    supplied = AccessContext(uuid4(), project_id, "admin", frozenset({"resources:read"}))
    trusted = AccessContext(supplied.user_id, project_id, "developer", supplied.scopes)
    events: list[str] = []

    class Session:
        async def scalar(self, _statement):
            return None

    class Unit:
        session = Session()

        async def run(self, operation, present):
            try:
                result = await operation()
            except Exception:
                events.append("rollback")
                raise
            events.append("commit")
            return present(result)

    class Container:
        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, kind, *, component=""):
            if kind is SqlAlchemyUnitOfWork:
                assert component == "platform_action"
                return Unit()
            assert kind is ReadResourceHandler

            class Handler:
                async def execute(self, message):
                    events.append("dispatch")
                    return message.access

            return Handler()

    async def project_roles(_session, actor_id, project_ids, *, membership_target_id):
        assert (actor_id, project_ids, membership_target_id) == (
            trusted.user_id,
            (project_id,),
            None,
        )
        events.append("membership")
        return {project_id: trusted.role}

    monkeypatch.setattr("devops_platform.infra.module.project_roles_for_operation", project_roles)
    host = DeveloperPlatformModule(Container(), Authorizer(False))

    result = asyncio.run(host.query(ReadResource(access=supplied, resource_id=uuid4())))
    assert result.is_fail
    assert isinstance(result.failure.error, CatalogForbidden)
    assert events == ["membership", "rollback"]


@pytest.mark.parametrize(("browser", "member"), [(False, True), (True, True), (True, False)])
def test_http_host_preserves_authenticated_actor_and_refreshes_project_role(
    monkeypatch, browser, member
) -> None:
    project_id = uuid4()
    user_id = uuid4()
    resource_id = uuid4()
    scopes = frozenset(ALL_SCOPES) if browser else frozenset({"resources:read"})
    supplied = (
        BrowserTargetAccess(user_id)
        if browser
        else AccessContext(user_id, project_id, "admin", scopes)
    )
    trusted = AccessContext(user_id, project_id, "developer", scopes)
    events: list[str] = []

    class Session:
        async def scalar(self, _statement):
            events.append("ownership")
            return SimpleNamespace(owner_id=user_id)

    class Unit:
        session = Session()

        async def run(self, operation, present):
            result = await operation()
            events.append("commit")
            return present(result)

    class Container:
        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, kind, *, component=""):
            if kind is SqlAlchemyUnitOfWork:
                assert component == "platform_action"
                return Unit()
            assert kind is ReadResourceHandler

            class Handler:
                async def execute(self, message):
                    events.append("dispatch")
                    return message.access

            return Handler()

    async def project_roles(_session, actor_id, project_ids, *, membership_target_id=None):
        assert (actor_id, project_ids, membership_target_id) == (
            trusted.user_id,
            (project_id,),
            None,
        )
        events.append("membership")
        return {project_id: trusted.role} if member else {}

    async def lookup(session, message):
        assert isinstance(session, Session)
        assert message.resource_id == resource_id
        events.append("target")
        return project_id

    monkeypatch.setattr("devops_platform.infra.module.project_roles_for_operation", project_roles)
    monkeypatch.setattr("devops_platform.infra.module.target_project_id", lookup)
    authorizer = Authorizer(True)
    host = DeveloperPlatformModule(Container(), authorizer)

    result = asyncio.run(host.query(ReadResource(access=supplied, resource_id=resource_id)))
    if not member:
        assert result.is_fail and result.failure.error.status == 404
        assert authorizer.requests == []
        assert events == ["target", "membership"]
        return

    assert result.is_ok and result.value == trusted
    assert authorizer.requests[0].subject_id == trusted.user_id
    assert authorizer.requests[0].project_id == project_id
    assert authorizer.requests[0].scopes == tuple(sorted(scopes))
    assert events == (["target"] if browser else []) + [
        "membership",
        "ownership",
        "dispatch",
        "commit",
    ]
