"""HTTP contract tests for platform resource request and read routes."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from dishka import Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.app import create_app
from api.platform.resources.schemas import ResourceRequest
from api.settings.config import BrowserCookiePolicy
from hub.application.interfaces.module import PlatformModule
from hub.application.interfaces.operation_progress import (
    OperationProgressReader,
)
from hub.application.projects.get_project.query import (
    GetProjectQuery,
)
from hub.application.projects.list_projects.query import (
    ListProjectsQuery,
)
from hub.application.projects.result import (
    EnvironmentDetails,
    ProjectDetails,
)
from hub.application.resource_management.get_operation.query import (
    GetOperationQuery,
)
from hub.application.resource_management.get_resource.query import (
    GetResourceQuery,
)
from hub.application.resource_management.list_resources.query import (
    ListResourcesQuery,
)
from hub.application.resource_management.read_models import (
    OperationDetails,
    ResourceDetails,
)
from hub.application.resource_management.submit_database_request.command import (  # noqa: E501
    RequestTemporaryDatabaseCommand,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.resource_management.operation import AcceptedResourceRequest
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.authentication.authenticate_session.handler import (
    AuthenticateSessionHandler,
)
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.interfaces.session_tokens import SessionTokenVerifier
from identity.contracts import AuthenticatedPrincipal
from identity.domain.errors import AuthenticationRejected
from identity.domain.records import MembershipDetails, SessionPrincipal
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.authorization.interfaces import (
    AuthenticationRequired,
    AuthorizationDecisionPort,
    RequestAuthenticator,
)
from shared.authorization.models import AuthorizationDecision, TrustedIdentity
from shared.result import Result

PROJECT_ID = UUID("11111111-1111-4111-8111-111111111111")
ENVIRONMENT_ID = UUID("22222222-2222-4222-8222-222222222222")
RESOURCE_ID = UUID("33333333-3333-4333-8333-333333333333")
OPERATION_ID = UUID("44444444-4444-4444-8444-444444444444")
OWNER_ID = UUID("55555555-5555-4555-8555-555555555555")
TOKEN = "t" * 43
NOW = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)


def _request_payload() -> dict[str, object]:
    return {
        "environment_id": str(ENVIRONMENT_ID),
        "version": "16",
        "display_name": "feature-db",
        "template_id": "postgres",
        "target_id": "local",
        "size_id": "small",
        "ttl_seconds": 1800,
    }


class FakePlatformQueries:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.errors: dict[str, Exception] = {}
        self.subscription_calls = 0
        self.credentials: RequestCredentials | None = None
        self.authenticator: RequestAuthenticator | None = None

    async def _authorize_command_or_query(self, command_or_query):
        assert self.credentials is not None and self.authenticator is not None
        principal = await self.authenticator.authenticate(self.credentials)
        update = {"actor_id": principal.actor_id}
        if hasattr(command_or_query, "project_id") and command_or_query.project_id is None:
            update["project_id"] = principal.project_id
        return command_or_query.model_copy(update=update)

    def _authorize(self, actor_id) -> None:
        if actor_id != OWNER_ID:
            raise AuthenticationRejected()

    def _raise_error(self, route: str) -> None:
        error = self.errors.get(route)
        if error is not None:
            raise error

    async def request_database(self, actor_id, project_id, command, key) -> AcceptedResourceRequest:
        self._authorize(actor_id)
        self._raise_error("request")
        self.calls.append(("request_database", actor_id, project_id, command, key))
        return AcceptedResourceRequest(resource_id=RESOURCE_ID, operation_id=OPERATION_ID)

    async def projects(self, actor_id):
        self._authorize(actor_id)
        self.calls.append(("projects", actor_id))
        return tuple(
            self._project_details(project_id) for project_id in (PROJECT_ID, ENVIRONMENT_ID)
        )

    async def project(self, actor_id, project_id) -> ProjectDetails:
        self._authorize(actor_id)
        self._raise_error("project")
        self.calls.append(("project", actor_id, project_id))
        return self._project_details(project_id)

    @staticmethod
    def _project_details(project_id):
        return ProjectDetails(
            project_id=project_id,
            name="demo",
            owning_team_id=uuid4(),
            owning_team_name="platform",
            configured=True,
            environments=(EnvironmentDetails(ENVIRONMENT_ID, "dev"),),
        )

    async def resources(self, actor_id, project_id, after, limit) -> tuple[ResourceDetails, ...]:
        self._authorize(actor_id)
        self._raise_error("resources")
        self.calls.append(("resources", actor_id, project_id, after, limit))
        return (self._resource(),)

    async def resource(self, actor_id, resource_id) -> ResourceDetails:
        self._authorize(actor_id)
        self._raise_error("resource")
        self.calls.append(("resource", actor_id, resource_id))
        return self._resource()

    async def operation(self, actor_id, operation_id) -> OperationDetails:
        self._authorize(actor_id)
        self._raise_error("operation")
        self.calls.append(("operation", actor_id, operation_id))
        return OperationDetails(
            id=OPERATION_ID,
            resource_id=RESOURCE_ID,
            action="provision",
            status="pending",
            attempts=0,
            next_attempt_at=NOW,
            error_code=None,
        )

    @staticmethod
    def _resource() -> ResourceDetails:
        return ResourceDetails(
            id=RESOURCE_ID,
            project_id=PROJECT_ID,
            owner_id=OWNER_ID,
            environment_id=ENVIRONMENT_ID,
            display_name="feature-db",
            template_id="postgres",
            target_id="local",
            size_id="small",
            desired_state="running",
            status="pending",
            revision=1,
            created_at=NOW,
            expires_at=NOW + timedelta(hours=1),
            failure_code=None,
        )

    async def execute(self, command):
        try:
            command = await self._authorize_command_or_query(command)
        except AuthenticationRequired:
            return Result.fail(AuthenticationRejected())
        assert isinstance(command, RequestTemporaryDatabaseCommand)
        result = await self.request_database(
            command.actor_id, command.project_id, command.request, command.idempotency_key
        )
        from hub.domain.resource_management.operation import (
            AcceptedResourceRequest,
        )

        return Result.ok(AcceptedResourceRequest(result.resource_id, result.operation_id))

    async def query(self, query):
        try:
            query = await self._authorize_command_or_query(query)
        except AuthenticationRequired:
            return Result.fail(AuthenticationRejected())
        if isinstance(query, ListProjectsQuery):
            return Result.ok(await self.projects(query.actor_id))
        if isinstance(query, GetProjectQuery):
            return Result.ok(await self.project(query.actor_id, query.project_id))
        if isinstance(query, ListResourcesQuery):
            return Result.ok(
                await self.resources(query.actor_id, query.project_id, query.after, query.limit)
            )
        if isinstance(query, GetResourceQuery):
            return Result.ok(await self.resource(query.actor_id, query.resource_id))
        if isinstance(query, GetOperationQuery):
            result = await self.operation(query.actor_id, query.operation_id)
            return result if isinstance(result, Result) else Result.ok(result)
        raise AssertionError(type(query))


class FakeIdentityModule:
    async def query(self, query):
        if isinstance(query, AuthenticateSessionQuery):
            if query.project_id is not None:
                return Result.ok(
                    await AuthenticateSessionHandler(
                        ProvisioningSessionRepository(), PassthroughHasher()
                    ).execute(query)
                )
            assert query.csrf_token is None
            return Result.ok(
                SessionPrincipal(
                    OWNER_ID,
                    "demo-user",
                    uuid4(),
                    None,
                    None,
                    None,
                    (),
                    (
                        MembershipDetails(PROJECT_ID, "first", "developer"),
                        MembershipDetails(ENVIRONMENT_ID, "second", "admin"),
                    ),
                    "csrf",
                )
            )
        assert isinstance(query, AuthenticateApiTokenQuery)
        if query.token != TOKEN:
            return Result.fail(AuthenticationRejected())
        return Result.ok(
            AuthenticatedPrincipal(
                OWNER_ID,
                PROJECT_ID,
                uuid4(),
                "developer",
                frozenset(("catalog:read", "resources:read", "resources:write")),
            )
        )


class ProvisioningSessionRepository:
    async def authorize_session_operation(
        self, token_digest, project_id, now, *, lock_for_mutation
    ):
        assert token_digest == "private-session"
        assert project_id == PROJECT_ID
        assert lock_for_mutation
        return SessionPrincipal(
            OWNER_ID,
            "demo-user",
            uuid4(),
            PROJECT_ID,
            "first",
            "developer",
            ("resources:write",),
            (MembershipDetails(PROJECT_ID, "first", "developer"),),
            "",
        )

    async def validate_csrf(self, token_digest, csrf_digest):
        assert token_digest == "private-session"
        return csrf_digest == "valid-csrf"


class PassthroughHasher:
    def digest(self, token):
        return token


class ApiOnlyPlatformProvider(Provider):
    @provide(scope=Scope.REQUEST)
    def credentials(self) -> RequestCredentials:
        return RequestCredentials()

    def __init__(self, queries: FakePlatformQueries) -> None:
        super().__init__()
        self.queries = queries

    @provide(scope=Scope.REQUEST)
    def platform_queries(
        self, credentials: RequestCredentials, authenticator: RequestAuthenticator
    ) -> PlatformModule:
        self.queries.credentials = credentials
        self.queries.authenticator = authenticator
        return self.queries

    @provide(scope=Scope.REQUEST)
    def operation_progress_reader(
        self, credentials: RequestCredentials, authenticator: RequestAuthenticator
    ) -> OperationProgressReader:
        self.queries.credentials = credentials
        self.queries.authenticator = authenticator

        class Reader(OperationProgressReader):
            async def read(self, operation_id):
                result = await self.queries.query(GetOperationQuery(operation_id=operation_id))
                return result if isinstance(result, Result) else Result.ok(result)

            @asynccontextmanager
            async def subscribe(self, operation_id):
                self.queries.subscription_calls += 1

                class Subscription:
                    async def wait(self, timeout):
                        await asyncio.sleep(timeout)
                        return False

                yield Subscription()

        reader = Reader()
        reader.queries = self.queries
        return reader

    @provide(scope=Scope.REQUEST)
    def identity_module(self) -> IdentityModule:
        return FakeIdentityModule()

    @provide(scope=Scope.REQUEST)
    def request_authenticator(self) -> RequestAuthenticator:
        return FakeRequestAuthenticator()

    @provide(scope=Scope.APP)
    def session_tokens(self) -> SessionTokenVerifier:
        return FakeSessionTokenVerifier()

    @provide(scope=Scope.APP)
    def cookie_policy(self) -> BrowserCookiePolicy:
        return BrowserCookiePolicy(False)

    @provide(scope=Scope.APP)
    def authorization(self) -> AuthorizationDecisionPort:
        class Allow:
            async def evaluate(self, request):
                return AuthorizationDecision(True, "unit-test")

        return Allow()


class FakeSessionTokenVerifier:
    def verify(self, token: str) -> bool:
        return token == "private-session"


class FakeRequestAuthenticator:
    async def authenticate(self, credentials: RequestCredentials) -> TrustedIdentity:
        supplied = credentials.identity
        if isinstance(supplied, str) and supplied == TOKEN:
            return TrustedIdentity(
                OWNER_ID,
                PROJECT_ID,
                "developer",
                ("catalog:read", "resources:read", "resources:write"),
            )
        if isinstance(supplied, SessionCredentials) and supplied.session_token == "private-session":
            if supplied.mutate and supplied.csrf_token != "valid-csrf":
                raise AuthenticationRequired()
            return TrustedIdentity(
                OWNER_ID,
                supplied.project_id or PROJECT_ID,
                "developer",
                ("resources:write",),
            )
        raise AuthenticationRequired()


def _client(queries: FakePlatformQueries) -> tuple[TestClient, object]:
    container = make_async_container(ApiOnlyPlatformProvider(queries), FastapiProvider())
    return TestClient(create_app(container=container)), container


def test_request_resource_returns_accepted_operation_and_forwards_private_inputs():
    queries = FakePlatformQueries()
    client, container = _client(queries)
    key = "feature-branch:42"
    try:
        with client:
            response = client.post(
                f"/api/v1/projects/{PROJECT_ID}/resources",
                headers={"Authorization": f"Bearer {TOKEN}", "Idempotency-Key": key},
                json=_request_payload(),
            )

        assert response.status_code == 202
        assert response.headers["location"] == f"/api/v1/operations/{OPERATION_ID}"
        assert response.json() == {
            "work_id": str(OPERATION_ID),
            "work_type": "resource_operation",
            "resource_id": str(RESOURCE_ID),
            "operation_id": str(OPERATION_ID),
            "status": "pending",
            "status_url": f"/api/v1/operations/{OPERATION_ID}",
            "events_url": f"/api/v1/operations/{OPERATION_ID}/events",
            "application_id": None,
            "step_id": None,
            "deployment_id": None,
            "replayed": False,
        }
        name, actor_id, project_id, command, forwarded_key = queries.calls[0]
        assert name == "request_database"
        assert actor_id == OWNER_ID
        assert project_id == PROJECT_ID
        assert command.project_id == PROJECT_ID
        assert command.environment_id == ENVIRONMENT_ID
        assert forwarded_key == key
    finally:
        asyncio.run(container.close())


@pytest.mark.parametrize(
    ("csrf_token", "status"), [("valid-csrf", 202), ("invalid-csrf", 401), (None, 401)]
)
def test_browser_provisioning_verifies_csrf_with_identity_before_platform(csrf_token, status):
    queries = FakePlatformQueries()
    client, container = _client(queries)
    headers = {
        "Origin": "http://localhost:3000",
        "Idempotency-Key": "feature-branch:42",
        "X-Project-ID": str(PROJECT_ID),
    }
    if csrf_token is not None:
        headers["X-CSRF-Token"] = csrf_token
    try:
        with client:
            client.cookies.set("devops_session", "private-session")
            response = client.post(
                f"/api/v1/projects/{PROJECT_ID}/resources", headers=headers, json=_request_payload()
            )
        assert response.status_code == status
        if status == 202:
            _, actor_id, project_id, _, _ = queries.calls[0]
            assert actor_id == OWNER_ID and project_id == PROJECT_ID
        else:
            assert queries.calls == []
    finally:
        asyncio.run(container.close())


@pytest.mark.parametrize(
    "headers",
    [
        {"Authorization": f"Bearer {TOKEN}"},
        {"Authorization": f"Bearer {TOKEN}", "Idempotency-Key": "invalid key"},
    ],
)
def test_request_requires_valid_idempotency_key(headers):
    queries = FakePlatformQueries()
    client, container = _client(queries)
    try:
        with client:
            response = client.post(
                f"/api/v1/projects/{PROJECT_ID}/resources", headers=headers, json=_request_payload()
            )
        assert response.status_code == 422
        assert queries.calls == []
    finally:
        asyncio.run(container.close())


@pytest.mark.parametrize(
    "field,value",
    [
        ("owner_id", str(OWNER_ID)),
        ("image", "unapproved/image:latest"),
        ("work_reference", {"repository": "someone/else", "branch": "main"}),
    ],
)
def test_request_contract_rejects_client_selected_owner_images_and_work_references(field, value):
    payload = _request_payload()
    payload[field] = value
    with pytest.raises(ValidationError):
        ResourceRequest.model_validate(payload)


@pytest.mark.parametrize("field", ["environment_id", "version"])
def test_request_contract_requires_environment_and_version(field):
    payload = _request_payload()
    del payload[field]
    with pytest.raises(ValidationError):
        ResourceRequest.model_validate(payload)


def test_platform_read_routes_return_project_resource_page_and_operation_schemas():
    queries = FakePlatformQueries()
    client, container = _client(queries)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    try:
        with client:
            projects = client.get("/api/v1/projects", headers=headers)
            project = client.get(f"/api/v1/projects/{PROJECT_ID}", headers=headers)
            page = client.get(f"/api/v1/projects/{PROJECT_ID}/resources?limit=10", headers=headers)
            resource = client.get(f"/api/v1/resources/{RESOURCE_ID}", headers=headers)
            operation = client.get(f"/api/v1/operations/{OPERATION_ID}", headers=headers)

        assert project.status_code == page.status_code == resource.status_code == 200
        assert operation.status_code == projects.status_code == 200
        assert [item["project_id"] for item in projects.json()] == [
            str(PROJECT_ID),
            str(ENVIRONMENT_ID),
        ]
        assert project.json()["environments"] == [{"id": str(ENVIRONMENT_ID), "name": "dev"}]
        assert page.json()["items"][0]["status"] == "pending"
        assert page.json()["next_cursor"] is None
        assert resource.json()["owner_id"] == str(OWNER_ID)
        assert operation.json()["status"] == "pending"
        assert not {"dsn", "password", "credentials", "ciphertext"} & set(resource.json())
        assert [call[0] for call in queries.calls] == [
            "projects",
            "project",
            "resources",
            "resource",
            "operation",
        ]
        assert all(call[1] == OWNER_ID for call in queries.calls)
    finally:
        asyncio.run(container.close())


def test_operation_events_stream_committed_snapshots_then_terminal_without_open_transaction(
    monkeypatch,
):
    queries = FakePlatformQueries()
    statuses = iter(("running", "running", "succeeded"))
    transaction_open = False

    async def operation(actor_id, operation_id):
        nonlocal transaction_open
        transaction_open = True
        queries._authorize(actor_id)
        queries.calls.append(("operation", actor_id, operation_id))
        result = OperationDetails(
            id=OPERATION_ID,
            resource_id=RESOURCE_ID,
            action="provision",
            status=next(statuses),
            attempts=1,
            next_attempt_at=NOW,
            error_code=None,
        )
        transaction_open = False
        return result

    queries.operation = operation

    async def sleep(_delay):
        assert transaction_open is False

    monkeypatch.setattr("api.platform.operations.routes.asyncio.sleep", sleep)
    client, container = _client(queries)
    try:
        with client:
            response = client.get(
                f"/api/v1/operations/{OPERATION_ID}/events",
                headers={"Authorization": f"Bearer {TOKEN}"},
            )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "event: operation.snapshot" in response.text
        assert "event: operation.terminal" in response.text
        assert response.text.count("id: ") == 2
        assert response.text.count(": keep-alive") == 1
        assert len(queries.calls) == 3
        assert queries.subscription_calls == 1
    finally:
        asyncio.run(container.close())


def test_operation_events_rejects_unauthenticated_requests_before_streaming():
    queries = FakePlatformQueries()
    client, container = _client(queries)
    try:
        with client:
            response = client.get(f"/api/v1/operations/{OPERATION_ID}/events")

        assert response.status_code == 401
        assert queries.calls == []
    finally:
        asyncio.run(container.close())


def test_operation_events_authorizes_operation_before_opening_listener():
    queries = FakePlatformQueries()

    async def unauthorized_operation(actor_id, operation_id):
        queries._authorize(actor_id)
        queries.calls.append(("operation", actor_id, operation_id))
        return Result.fail(AuthenticationRejected())

    queries.operation = unauthorized_operation
    client, container = _client(queries)
    try:
        with client:
            response = client.get(
                f"/api/v1/operations/{OPERATION_ID}/events",
                headers={"Authorization": f"Bearer {TOKEN}"},
            )

        assert response.status_code == 401
        assert queries.subscription_calls == 0
        assert len(queries.calls) == 1
    finally:
        asyncio.run(container.close())


def test_browser_project_list_preserves_all_memberships() -> None:
    queries = FakePlatformQueries()
    client, container = _client(queries)
    try:
        with client:
            client.cookies.set("devops_session", "private-session")
            response = client.get("/api/v1/projects")
        assert response.status_code == 200
        assert {item["project_id"] for item in response.json()} == {
            str(PROJECT_ID),
            str(ENVIRONMENT_ID),
        }
        assert queries.calls == [("projects", OWNER_ID)]
    finally:
        asyncio.run(container.close())


@pytest.mark.parametrize("authorization", [None, "Basic invalid"])
def test_platform_routes_share_bearer_authentication_errors(authorization):
    queries = FakePlatformQueries()
    client, container = _client(queries)
    headers = {} if authorization is None else {"Authorization": authorization}
    try:
        with client:
            response = client.get(f"/api/v1/projects/{PROJECT_ID}", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["request_id"] == response.headers["x-request-id"]
    finally:
        asyncio.run(container.close())


@pytest.mark.parametrize(
    "route,error,status",
    [
        (
            "request",
            PlatformRequestError("idempotency_conflict", "Request conflicts with prior state", 409),
            409,
        ),
        ("project", PlatformRequestError("not_found", "Resource or project not found", 404), 404),
    ],
)
def test_expected_platform_errors_are_sanitized_correlated_and_uncacheable(route, error, status):
    queries = FakePlatformQueries()
    queries.errors[route] = error
    client, container = _client(queries)
    try:
        with client:
            if route == "request":
                response = client.post(
                    f"/api/v1/projects/{PROJECT_ID}/resources",
                    headers={"Authorization": f"Bearer {TOKEN}", "Idempotency-Key": "key-1"},
                    json=_request_payload(),
                )
            else:
                response = client.get(
                    f"/api/v1/projects/{PROJECT_ID}", headers={"Authorization": f"Bearer {TOKEN}"}
                )
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["request_id"] == response.headers["x-request-id"]
        assert response.json()["code"] == error.code
        assert "SELECT" not in response.text
        assert "password" not in response.text
    finally:
        asyncio.run(container.close())


def test_resource_collection_pagination_is_bounded_by_http_contract():
    queries = FakePlatformQueries()
    client, container = _client(queries)
    try:
        with client:
            response = client.get(
                f"/api/v1/projects/{PROJECT_ID}/resources?limit=101",
                headers={"Authorization": f"Bearer {TOKEN}"},
            )
        assert response.status_code == 422
        assert queries.calls == []
    finally:
        asyncio.run(container.close())


def test_resource_collection_uses_lookahead_and_cursor_round_trip(monkeypatch):
    queries = FakePlatformQueries()
    client, container = _client(queries)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    path = f"/api/v1/projects/{PROJECT_ID}/resources"
    first = queries._resource()
    second = replace(first, id=UUID(int=RESOURCE_ID.int + 1))

    async def resources(actor_id, project_id, after, limit):
        rows = (first, second)
        return tuple(row for row in rows if after is None or row.id > after)

    monkeypatch.setattr(queries, "resources", resources)
    try:
        with client:
            response = client.get(path, headers=headers, params={"limit": 1})
            assert response.status_code == 200
            first_page = response.json()
            assert [item["id"] for item in first_page["items"]] == [str(first.id)]
            cursor = first_page["next_cursor"]
            assert cursor
            response = client.get(path, headers=headers, params={"limit": 1, "cursor": cursor})
            assert response.status_code == 200
            last_page = response.json()
            assert [item["id"] for item in last_page["items"]] == [str(second.id)]
            assert last_page["next_cursor"] is None
    finally:
        asyncio.run(container.close())


if __name__ == "__main__":
    pytest.main([__file__])
