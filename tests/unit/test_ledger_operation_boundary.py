import asyncio
from uuid import uuid4

import pytest
from dishka import Provider, Scope, provide
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from test_operation_lifecycle import CapturedResponses, FakeSession

from api.app import create_app
from backend import BackendContainer
from backend_settings import BackendSettings
from devops_platform.application.resource_management.list_resources.handler import (
    ReadResourcesHandler,
)
from devops_platform.application.resource_management.submit_database_request.handler import (
    RequestTemporaryDatabaseHandler,
)
from devops_platform.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from devops_platform.application.shared.errors import PlatformRequestError
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.interfaces.dispatch import IdentityModule
from identity.contracts import AuthenticatedPrincipal
from shared.authorization.interfaces import AuthorizationDecisionPort
from shared.authorization.models import AuthorizationDecision
from shared.db.settings import DatabaseSettings
from shared.db.unit_of_work import SqlAlchemyUnitOfWork
from shared.result import Result


def test_platform_di_binds_both_context_repositories_to_one_operation_session():
    backend_settings = BackendSettings(token_pepper="p" * 40)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost:1/devops_hub_test"
    )
    container = BackendContainer(backend_settings, database_settings).combined()

    async def run():
        try:
            async with container() as scope:
                snapshots = []
                for _ in range(2):
                    async with scope(scope=Scope.ACTION) as action_scope:
                        request = await action_scope.get(
                            RequestTemporaryDatabaseHandler, component="platform_action"
                        )
                        read = await action_scope.get(
                            ReadResourcesHandler, component="platform_action"
                        )
                        unit = await action_scope.get(
                            SqlAlchemyUnitOfWork, component="platform_action"
                        )
                        assert request.repository._session is read.repository._session
                        assert read.repository._session is unit.session
                        snapshots.append((request.repository, read.repository, unit.session))
                        await unit.session.close()
                assert snapshots[0][0] is not snapshots[1][0]
                assert snapshots[0][1] is not snapshots[1][1]
                assert snapshots[0][2] is not snapshots[1][2]
        finally:
            await container.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "outcome", ["accepted", "commit_failure", "request_conflict", "membership_revoked"]
)
def test_http_ledger_authentication_and_commit_precede_success(outcome, monkeypatch):
    user, project, token_id, resource_id, operation_id = (uuid4() for _ in range(5))
    events = []
    session = FakeSession(
        fail_commit=SQLAlchemyError("private database detail")
        if outcome == "commit_failure"
        else None
    )
    captured = []

    class Identity:
        async def query(self, query):
            assert query == AuthenticateApiTokenQuery(
                token="synthetic-raw-bearer-token-for-operation"
            )
            assert session.events == []
            events.append("authenticate")
            return Result.ok(
                AuthenticatedPrincipal(
                    user, project, token_id, "admin", frozenset({"resources:write"})
                )
            )

    async def current_roles(active_session, actor_id, project_ids, *, membership_target_id):
        assert active_session is session
        assert session.events == ["begin"]
        assert (actor_id, project_ids, membership_target_id) == (user, (project,), None)
        events.append("membership")
        return {} if outcome == "membership_revoked" else {project: "developer"}

    monkeypatch.setattr("devops_platform.infra.module.project_roles_for_operation", current_roles)

    class Requester:
        async def execute(self, message):
            access, command, key = message.access, message.request, message.idempotency_key
            assert events == ["authenticate", "membership", "authorize"]
            assert access.project_id == command.project_id == project
            assert access.user_id == user
            assert access.role == "developer"
            assert key == "test-request"
            captured.append(command)
            if outcome == "request_conflict":
                raise PlatformRequestError("idempotency_conflict", "Request conflicts", 409)
            return AcceptedDatabaseRequest(resource_id, operation_id)

    requester = Requester()
    unit = SqlAlchemyUnitOfWork(session)

    class Override(Provider):
        @provide(scope=Scope.REQUEST, override=True)
        def identity(self) -> IdentityModule:
            return Identity()

    class ActionOverride(Provider):
        @provide(scope=Scope.ACTION, override=True)
        def unit(self) -> SqlAlchemyUnitOfWork:
            return unit

        @provide(scope=Scope.ACTION, override=True)
        def request_handler(self) -> RequestTemporaryDatabaseHandler:
            return requester

    class AuthorizationOverride(Provider):
        @provide(scope=Scope.APP, override=True)
        def authorization(self) -> AuthorizationDecisionPort:
            class Allow:
                async def evaluate(self, request):
                    assert request.role == "developer"
                    assert request.scopes == ("resources:write",)
                    events.append("authorize")
                    return AuthorizationDecision(True, "unit-test")

            return Allow()

    backend_settings = BackendSettings(token_pepper="p" * 40)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost:1/devops_hub_test"
    )
    container = BackendContainer(
        backend_settings,
        database_settings,
        overrides=(
            Override(),
            ActionOverride(component="platform_action"),
            AuthorizationOverride(),
        ),
    ).combined()
    capture = CapturedResponses(create_app(container=container))
    try:
        with TestClient(capture) as client:
            response = client.post(
                f"/api/v1/projects/{project}/resources",
                headers={
                    "Authorization": "Bearer synthetic-raw-bearer-token-for-operation",
                    "Idempotency-Key": "test-request",
                },
                json={
                    "environment_id": str(uuid4()),
                    "version": "16",
                    "display_name": "test-db",
                    "template_id": "postgres",
                    "target_id": "local",
                    "size_id": "small",
                    "ttl_seconds": 3600,
                },
            )
        expected = {
            "accepted": 202,
            "commit_failure": 503,
            "request_conflict": 409,
            "membership_revoked": 403,
        }[outcome]
        assert response.status_code == expected
        assert capture.statuses == [expected]
        if outcome == "membership_revoked":
            assert events == ["authenticate", "membership"]
            assert not captured
        else:
            assert len(captured) == 1
        assert "private database" not in response.text
        assert session.events[-1] == "close"
        if outcome == "accepted":
            assert session.events == ["begin", "commit", "close"]
            assert response.json()["operation_id"] == str(operation_id)
        else:
            assert "rollback" in session.events
    finally:
        asyncio.run(container.close())
