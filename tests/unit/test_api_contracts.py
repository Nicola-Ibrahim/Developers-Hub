import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from dishka import Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider
from fastapi import Query
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.app import create_app
from api.hub.integrations.schemas import ConnectProviderRequest
from api.hub.resources.schemas import RenewRequest, ResourceRequest, ResourceView
from api.settings.config import APISettings, BrowserCookiePolicy, get_api_settings
from backend_settings import BackendSettings
from hub.application.resources.catalog import (
    ApprovedResourceCatalog,
    ListCatalogHandler,
    ListCatalogQuery,
)
from hub.contracts import HubFacade
from identity.application.profile.get_profile import GetProfileQuery, GetProfileResult
from identity.contracts import AuthenticatedPrincipal, IdentityFacade
from identity.infra.security.opaque_secrets import token_digest
from shared.application.interfaces.readiness import ReadinessProbe
from shared.authorization.credentials import RequestCredentials
from shared.authorization.interfaces import AuthorizationDecisionPort
from shared.authorization.models import AuthorizationDecision
from shared.db.settings import DatabaseSettings
from shared.result import Result


class AllowAuthorization:
    async def evaluate(self, request):
        return AuthorizationDecision(True, "unit-test")


def settings():
    return (
        BackendSettings(token_pepper="unit-test-pepper-" * 3),
        DatabaseSettings(
            database_url="postgresql+psycopg://localhost:1/devops_hub_test",
            database_connect_timeout=1,
        ),
    )


def configured_app(*, api_settings=None):
    backend_settings, database_settings = settings()
    return create_app(
        backend_settings,
        database_settings=database_settings,
        api_settings=api_settings,
    )


def test_liveness_and_openapi_do_not_connect_or_migrate():
    with TestClient(configured_app()) as client:
        assert client.get("/health/live").json() == {"status": "alive"}
        spec = client.get("/openapi.json").json()
        assert "/api/v1/me" not in spec["paths"]
        assert "/api/v1/me/tokens" not in spec["paths"]
        assert "HTTPBearer" not in spec["components"].get("securitySchemes", {})
        assert spec["paths"]["/api/v1/projects/{project_id}/resources"]["post"]["responses"]["202"]
        assert spec["paths"][
            "/api/v1/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/events"
        ]["get"]["responses"]["200"]["content"]["text/event-stream"]
        assert spec["paths"][
            "/api/v1/projects/{project_id}/repositories/{repository_id}/managed-deployments/{deployment_id}/events"
        ]["get"]["responses"]["200"]["content"]["text/event-stream"]
        assert (
            spec["paths"]["/api/v1/projects/{project_id}/resources"]["post"]["responses"]["202"][
                "headers"
            ]["Location"]["schema"]["type"]
            == "string"
        )
        assert "Location" not in spec["paths"]["/api/v1/projects/{project_id}/resources"]["get"][
            "responses"
        ]["200"].get("headers", {})
        assert (
            "Location"
            in spec["paths"]["/api/v1/resources/{resource_id}"]["delete"]["responses"]["202"][
                "headers"
            ]
        )
        assert client.get("/health/ready").status_code == 503


def test_github_connector_accepts_exactly_one_token_or_installation_id():
    assert ConnectProviderRequest(installation_id=123).installation_id == 123
    assert ConnectProviderRequest(access_token="provider-token").access_token is not None
    with pytest.raises(ValidationError):
        ConnectProviderRequest()
    with pytest.raises(ValidationError):
        ConnectProviderRequest(access_token="provider-token", installation_id=123)
    with pytest.raises(ValidationError):
        ConnectProviderRequest(installation_id=True)


def test_api_settings_load_prefixed_environment_and_configure_fastapi(monkeypatch):
    monkeypatch.setenv("API_TITLE", "Internal Developer Platform")
    monkeypatch.setenv("API_VERSION", "2.3.0")
    monkeypatch.setenv("API_OPENAPI_URL", "/schema.json")
    monkeypatch.setenv(
        "API_ALLOWED_ORIGINS", '["https://dashboard.example","https://preview.example"]'
    )
    monkeypatch.setenv("API_TRUSTED_HOSTS", '["testserver","api.example"]')
    get_api_settings.cache_clear()
    try:
        loaded = get_api_settings()
        assert loaded.title == "Internal Developer Platform"
        assert loaded.version == "2.3.0"
        assert loaded.openapi_url == "/schema.json"
        assert loaded.allowed_origins == (
            "https://dashboard.example",
            "https://preview.example",
        )
        assert loaded.trusted_hosts == ("testserver", "api.example")

        app = configured_app(api_settings=loaded)
        assert app.title == loaded.title
        assert app.version == loaded.version
        assert app.openapi_url == "/schema.json"
        with TestClient(app) as client:
            response = client.options(
                "/health/live",
                headers={
                    "Origin": "https://dashboard.example",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "authorization",
                },
            )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "https://dashboard.example"
        assert response.headers["access-control-allow-credentials"] == "true"
    finally:
        get_api_settings.cache_clear()


def test_api_settings_validate_required_metadata():
    with pytest.raises(ValidationError):
        APISettings(title="")


def test_api_settings_reject_wildcard_credentials_origin():
    with pytest.raises(ValidationError):
        APISettings(allowed_origins="*")


def test_optional_empty_environment_secrets_disable_integrations(monkeypatch):
    monkeypatch.setenv("BACKEND_RESOURCE_KEY", "")
    monkeypatch.setenv("API_METRICS_TOKEN", "")

    backend_settings = BackendSettings(token_pepper="required-test-pepper-" * 2)
    api_settings = APISettings()

    assert backend_settings.resource_key is None
    assert api_settings.metrics_token is None


def test_required_empty_token_pepper_environment_still_fails(monkeypatch):
    monkeypatch.setenv("BACKEND_TOKEN_PEPPER", "")
    with pytest.raises(ValidationError):
        BackendSettings()


def test_database_settings_read_runtime_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://platform:private@db.example/platform")
    monkeypatch.setenv("BACKEND_TOKEN_PEPPER", "runtime-secret-pepper-value-123456")
    monkeypatch.setenv("DATABASE_POOL_SIZE", "12")

    database_settings = DatabaseSettings()
    backend_settings = BackendSettings()

    assert database_settings.database_url.get_secret_value().startswith(
        "postgresql+psycopg://platform:private@db.example/platform"
    )
    assert database_settings.database_pool_size == 12
    assert "private" not in repr(database_settings)
    assert "runtime-secret" not in repr(backend_settings)


def test_database_settings_require_database_url_from_environment(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError):
        DatabaseSettings()


@pytest.mark.parametrize("header", [None, "Bearer short", "Basic not-a-token"])
def test_missing_or_malformed_identity_fails_before_database_access(header):
    with TestClient(configured_app()) as client:
        response = client.get(
            "/api/v1/me/profile", headers={"Authorization": header} if header else {}
        )
        assert response.status_code == 401
        assert "www-authenticate" not in response.headers
        assert response.json()["request_id"] == response.headers["x-request-id"]
        assert response.headers["cache-control"] == "no-store"


def test_database_errors_do_not_echo_credentials_or_internals():
    backend_settings = BackendSettings(token_pepper="test-pepper-" * 4)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://private_user:private_password@localhost:1/private_db",
        database_connect_timeout=1,
    )
    from identity.infra.security.jwt import JwtSessionTokens

    now = datetime.now(UTC)
    user_id, session_id = uuid4(), uuid4()
    session = JwtSessionTokens(backend_settings.token_pepper.get_secret_value()).issue(
        str(user_id), session_id, now, now + timedelta(minutes=5)
    )
    with TestClient(create_app(backend_settings, database_settings=database_settings)) as client:
        response = client.get("/api/v1/me/profile", headers={"Cookie": f"devops_session={session}"})
        assert response.status_code == 503
        assert "private_" not in response.text
        assert "SELECT" not in response.text


def test_validation_and_unexpected_errors_are_sanitized():
    app = configured_app()

    @app.get("/test-validation")
    def validate(value: int = Query()):
        return value

    @app.get("/test-failure")
    def fail():
        raise RuntimeError("database-password-secret")

    with TestClient(app) as client:
        response = client.get("/test-validation", params={"value": "submitted-secret"})
        assert response.status_code == 422
        assert "submitted-secret" not in response.text
        response = client.get("/test-failure")
        assert response.status_code == 500
        assert "database-password-secret" not in response.text


def test_http_exception_headers_are_preserved():
    from fastapi import HTTPException

    app = configured_app()

    @app.get("/test-headers")
    def fail():
        raise HTTPException(
            status_code=405,
            headers={"Allow": "GET, POST", "WWW-Authenticate": 'Bearer realm="api"'},
        )

    with TestClient(app) as client:
        response = client.get("/test-headers")

    assert response.status_code == 405
    assert response.headers["allow"] == "GET, POST"
    assert response.headers["www-authenticate"] == 'Bearer realm="api"'


def test_unexpected_error_log_is_request_correlated_and_secret_safe(caplog):
    caplog.set_level(logging.INFO, logger="api.core.middlewares.request_boundary")
    app = configured_app()

    @app.get("/test-secret-error")
    def fail():
        raise RuntimeError("database-password-secret")

    with TestClient(app) as client:
        response = client.get("/test-secret-error")

    record = next(
        record for record in caplog.records if record.message == "Unhandled API exception"
    )
    assert record.request_id == response.headers["x-request-id"]
    assert record.exception_type == "RuntimeError"
    request_record = next(
        record for record in caplog.records if record.message == "HTTP request completed"
    )
    assert request_record.request_id == response.headers["x-request-id"]
    assert request_record.method == "GET"
    assert request_record.route == "/test-secret-error"
    assert request_record.status_code == 500
    assert request_record.duration_ms >= 0
    assert "database-password-secret" not in caplog.text


@pytest.mark.parametrize(
    "field,value", [("owner_id", str(uuid4())), ("image", "untrusted"), ("ttl_seconds", True)]
)
def test_resource_contract_rejects_owner_injection_arbitrary_image_and_boolean_ttl(field, value):
    payload = {
        "environment_id": str(uuid4()),
        "version": "16",
        "display_name": "Feature database",
        "template_id": "postgres",
        "target_id": "local",
        "size_id": "small",
        field: value,
    }
    with pytest.raises(ValidationError):
        ResourceRequest.model_validate(payload)


def test_renew_contract_requires_timezone_and_public_views_omit_secrets():
    with pytest.raises(ValidationError):
        RenewRequest(expected_revision=1, expires_at=datetime(2026, 10, 31))
    now = datetime.now(UTC)
    view = ResourceView(
        id=uuid4(),
        project_id=uuid4(),
        owner_id=uuid4(),
        environment_id=None,
        display_name="db",
        template_id="postgres",
        target_id="local",
        size_id="small",
        desired_state="running",
        status="pending",
        revision=1,
        created_at=now,
        expires_at=now + timedelta(hours=1),
    )
    assert not {"dsn", "password", "credentials", "ciphertext"} & view.model_dump().keys()


def test_config_and_token_fingerprints_do_not_expose_secrets():
    backend_settings, database_settings = settings()
    assert backend_settings.token_pepper.get_secret_value() not in repr(backend_settings)
    assert database_settings.database_url.get_secret_value() not in repr(database_settings)
    assert token_digest("token", "pepper-one") != token_digest("token", "pepper-two")
    with pytest.raises(ValidationError) as error:
        DatabaseSettings(database_url="sqlite:///secret")
        assert "sqlite:///secret" not in str(error.value)


def test_http_transport_works_with_fake_browser_application_ports():
    project = uuid4()
    user_id = uuid4()

    class Ready:
        async def inspect(self):
            return "ready"

    class FakeIdentityQuery:
        async def query(self, query):
            assert isinstance(query, GetProfileQuery)
            return Result.ok(GetProfileResult(user_id=user_id, username="alice", display_name=None))

        async def authenticate(self, session_token, **kwargs):
            return Result.ok(AuthenticatedPrincipal(user_id, uuid4()))

    class FakeHubFacade:
        async def query(self, query):
            assert isinstance(query, ListCatalogQuery)
            return Result.ok(await ListCatalogHandler(ApprovedResourceCatalog()).execute(query))

    class FakeCapabilities(Provider):
        @provide(scope=Scope.REQUEST)
        def credentials(self) -> RequestCredentials:
            return RequestCredentials()

        @provide(scope=Scope.REQUEST)
        def authenticate(self) -> IdentityFacade:
            return FakeIdentityQuery()

        @provide(scope=Scope.REQUEST)
        def platform(self) -> HubFacade:
            return FakeHubFacade()

        @provide(scope=Scope.APP)
        def readiness(self) -> ReadinessProbe:
            return Ready()

        @provide(scope=Scope.APP)
        def authorization(self) -> AuthorizationDecisionPort:
            return AllowAuthorization()

        @provide(scope=Scope.APP)
        def browser_cookie_policy(self) -> BrowserCookiePolicy:
            return BrowserCookiePolicy(False)

    container = make_async_container(FakeCapabilities(), FastapiProvider())
    with TestClient(create_app(container=container)) as client:
        client.cookies.set("devops_session", "browser-session")
        headers = {"X-CSRF-Token": "csrf", "Origin": "http://localhost:3000"}
        me = client.get("/api/v1/me/profile")
        assert me.status_code == 200
        assert me.headers["cache-control"] == "no-store"
        catalog = client.get(f"/api/v1/projects/{project}/catalog", headers=headers)
        assert catalog.json()["project_id"] == str(project)
        option = catalog.json()["templates"][0]
        assert option["requestable"] is False
        assert option["unavailable_reason"] == "provider_not_enabled"
        assert option["size"]["storage_enforcement"] == "reservation_only"
        assert client.get("/health/ready").status_code == 200
        assert (
            client.post(f"/api/v1/projects/{project}/catalog", headers=headers).status_code == 405
        )

    asyncio.run(container.close())
