import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from dishka import Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider, setup_dishka
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from api.core.dependencies import ProjectAccess, TargetAccess
from api.core.errors import APIError, handle_api_error, handle_validation_error
from api.core.middlewares.request_boundary import request_boundary
from api.core.pagination import decode_cursor, encode_cursor, parse_cursor_timestamp
from api.core.schemas import Contract
from api.settings.config import BrowserCookiePolicy
from devops_platform.application.shared.dto import BrowserTargetAccess
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.interfaces.session_tokens import SessionTokenVerifier
from identity.contracts import AuthenticatedPrincipal
from identity.domain.records import SessionPrincipal
from shared.authorization.credentials import RequestCredentials
from shared.result import Result


@pytest.mark.parametrize("value", ["", "-", "e30", "A" * 513])
def test_invalid_cursor_returns_sanitized_error(value):
    with pytest.raises(APIError, match="Pagination cursor is invalid") as error:
        decode_cursor(value, str)
    assert error.value.status == 400
    assert error.value.code == "invalid_cursor"


def test_cursor_round_trips_typed_values():
    identifier = uuid4()
    timestamp = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    cursor = encode_cursor(timestamp.isoformat(), str(identifier))

    assert re.fullmatch(r"[A-Za-z0-9_-]+", cursor)
    assert decode_cursor(cursor, parse_cursor_timestamp, UUID) == (
        timestamp,
        identifier,
    )
    with pytest.raises(APIError, match="Pagination cursor is invalid"):
        decode_cursor(encode_cursor("2026-12-03T10:00:00"), parse_cursor_timestamp)


def test_validation_details_hide_inputs_and_unknown_property_names():
    class Payload(Contract):
        project_id: int

    app = FastAPI()

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        request.state.request_id = str(uuid4())
        return await handle_validation_error(request, error)

    @app.post("/")
    def create(body: Payload):
        return body

    response = TestClient(app).post("/", json={"project_id": "private-value", "private-key": 1})

    assert response.status_code == 422
    assert response.json()["details"] == [
        {"location": ["body", "project_id"], "code": "int_parsing"},
        {"location": ["body"], "code": "extra_forbidden"},
    ]
    assert "private" not in response.text


def test_project_access_uses_path_and_preserves_credential_scope():
    selected_project = uuid4()
    user_id = uuid4()

    class Identity:
        async def query(self, query):
            if isinstance(query, AuthenticateApiTokenQuery):
                return Result.ok(
                    AuthenticatedPrincipal(
                        user_id, selected_project, uuid4(), "developer", frozenset()
                    )
                )
            assert isinstance(query, AuthenticateSessionQuery)
            return Result.ok(
                SessionPrincipal(
                    user_id,
                    "user",
                    uuid4(),
                    query.project_id,
                    None,
                    "developer",
                    (),
                    (),
                    "",
                )
            )

    class SessionVerifier:
        def verify(self, token: str) -> bool:
            return token == "session"

    class CredentialsProvider(Provider):
        @provide(scope=Scope.REQUEST)
        def identity(self) -> IdentityModule:
            return Identity()

        @provide(scope=Scope.REQUEST)
        def credentials(self) -> RequestCredentials:
            return RequestCredentials()

        @provide(scope=Scope.APP)
        def verifier(self) -> SessionTokenVerifier:
            return SessionVerifier()

        @provide(scope=Scope.APP)
        def browser_policy(self) -> BrowserCookiePolicy:
            return BrowserCookiePolicy(False)

    app = FastAPI()
    app.middleware("http")(request_boundary)
    app.add_exception_handler(APIError, handle_api_error)

    @app.get("/projects/{project_id}/items")
    def list_items(access: ProjectAccess):
        return {"project_id": access.project_id}

    @app.get("/items/{item_id}")
    def get_item(access: TargetAccess):
        return {"resolve_ownership": isinstance(access, BrowserTargetAccess)}

    container = make_async_container(CredentialsProvider(), FastapiProvider())
    setup_dishka(container, app)
    with TestClient(app) as client:
        requested = uuid4()
        path = f"/projects/{requested}/items"
        token = {"Authorization": "Bearer token"}
        assert client.get(path, headers=token).status_code == 403
        assert client.get(f"/projects/{selected_project}/items", headers=token).status_code == 200
        assert client.get("/items/101", headers=token).json() == {"resolve_ownership": False}

        client.cookies.set("devops_session", "session")
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {"project_id": str(requested)}
        conflict = client.get(path, headers={"X-Project-ID": str(selected_project)})
        assert conflict.status_code == 400
        assert conflict.json()["code"] == "project_context_conflict"
        assert client.get("/items/101").json() == {"resolve_ownership": True}
