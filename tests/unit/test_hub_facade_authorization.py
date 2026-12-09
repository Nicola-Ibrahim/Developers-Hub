"""Hub authenticates with Identity, authorizes with OPA, then dispatches in ACTION."""

import asyncio
from uuid import uuid4

from dishka import Scope
from handler_registries import HUB_HANDLERS

from hub.application.projects.get_project.handler import ReadProjectHandler
from hub.application.projects.get_project.query import GetProjectQuery
from hub.infra.facade import HubFacade
from hub.infra.persistence.authorization_facts import AuthorizationFactsReader
from identity.contracts import AuthenticatedPrincipal, IdentityServiceUnavailable
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.authorization.interfaces import AuthenticationRequired, AuthorizationDecisionPort
from shared.authorization.models import AuthorizationDecision, AuthorizationRequest
from shared.db.unit_of_work import SqlAlchemyUnitOfWork
from shared.result import Result


class _Identity:
    def __init__(self, result):
        self.result = result
        self.credentials = []

    async def authenticate(self, session_token, **kwargs):
        self.credentials.append((session_token, kwargs))
        return self.result


class _Container:
    def __init__(self, reader, authorizer, handler):
        self.reader, self.authorizer, self.handler = reader, authorizer, handler
        self.entered = False
        self.commits = 0
        self.in_transaction = False

    def __call__(self, *, scope):
        assert scope is Scope.ACTION
        return self

    async def __aenter__(self):
        self.entered = True
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, dependency):
        if dependency is AuthorizationFactsReader:
            return self.reader
        if dependency is AuthorizationDecisionPort:
            return self.authorizer
        if dependency is SqlAlchemyUnitOfWork:
            container = self

            class Unit:
                async def run(self, action, materialize):
                    container.in_transaction = True
                    try:
                        result = await action()
                        container.commits += 1
                        return materialize(result)
                    finally:
                        container.in_transaction = False

            return Unit()
        if dependency is ReadProjectHandler:
            return self.handler
        raise AssertionError(f"unexpected dependency: {dependency}")


class _Reader:
    def __init__(self, actor_id, project_id):
        self.actor_id, self.project_id = actor_id, project_id
        self.operations = []
        self.container = None

    async def read(self, *, subject_id, operation):
        assert self.container.in_transaction
        self.operations.append(operation)
        assert subject_id == self.actor_id
        return AuthorizationRequest(
            subject_id=subject_id,
            action="",
            resource_kind="projects",
            project_id=self.project_id,
            requested_project_id=self.project_id,
            role="admin",
        )


class _Authorizer:
    def __init__(self, allowed):
        self.allowed = allowed
        self.requests = []
        self.container = None

    async def evaluate(self, request):
        assert self.container.in_transaction
        self.requests.append(request)
        return AuthorizationDecision(self.allowed, "unit-test")


def _facade(identity_result, *, allowed=True):
    user_id = identity_result.value.user_id if identity_result.is_ok else uuid4()
    project_id = uuid4()
    identity = _Identity(identity_result)
    reader = _Reader(user_id, project_id)
    authorizer = _Authorizer(allowed)
    calls = []

    class Handler:
        async def execute(self, query):
            calls.append(query)
            return "project-view"

    container = _Container(reader, authorizer, Handler())
    reader.container = authorizer.container = container
    credentials = RequestCredentials(SessionCredentials("browser-jwt", project_id=project_id))
    facade = HubFacade(container, identity, credentials, HUB_HANDLERS)
    return facade, identity, reader, authorizer, calls, container, user_id, project_id


def test_hub_stops_when_identity_rejects_browser_session():
    facade, identity, _, _, calls, container, _, project_id = _facade(
        Result.fail(AuthenticationRequired())
    )
    result = asyncio.run(facade.query(GetProjectQuery(project_id=project_id)))
    assert result.is_fail
    assert isinstance(result.failure.error, AuthenticationRequired)
    assert identity.credentials[0][0] == "browser-jwt"
    assert calls == []
    assert not container.entered


def test_identity_store_outage_is_preserved_as_service_unavailable():
    facade, _, _, _, calls, container, _, project_id = _facade(
        Result.fail(IdentityServiceUnavailable())
    )
    result = asyncio.run(facade.query(GetProjectQuery(project_id=project_id)))
    assert result.is_fail
    assert isinstance(result.failure.error, IdentityServiceUnavailable)
    assert calls == []
    assert not container.entered


def test_opa_denial_prevents_handler_and_transaction_commit():
    facade, _, _, _, calls, container, _, project_id = _facade(
        Result.ok(AuthenticatedPrincipal(uuid4(), uuid4())), allowed=False
    )
    result = asyncio.run(facade.query(GetProjectQuery(project_id=project_id)))
    assert result.is_fail
    assert calls == []
    assert container.commits == 0


def test_authorized_query_dispatches_with_trusted_actor_inside_action():
    user_id = uuid4()
    project_id = uuid4()
    identity = _Identity(Result.ok(AuthenticatedPrincipal(user_id, uuid4())))
    reader = _Reader(user_id, project_id)
    authorizer = _Authorizer(True)
    calls = []

    class Handler:
        async def execute(self, query):
            calls.append(query)
            return "project-view"

    container = _Container(reader, authorizer, Handler())
    reader.container = authorizer.container = container
    credentials = RequestCredentials(SessionCredentials("browser-jwt"))
    facade = HubFacade(container, identity, credentials, HUB_HANDLERS)
    result = asyncio.run(facade.query(GetProjectQuery(project_id=project_id)))
    assert result.is_ok and result.value == "project-view"
    assert calls[0].actor_id == user_id
    assert authorizer.requests[0].action == "projects.get"
    assert authorizer.requests[0].role == "admin"
    assert container.commits == 1
