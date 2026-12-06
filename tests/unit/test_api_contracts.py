import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from dishka import Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import FastapiProvider
from fastapi import Query
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.app import create_app
from api.platform.application_delivery.schemas import ApplicationCreate, DeploymentView
from api.platform.resources.schemas import RenewRequest, ResourceRequest, ResourceView
from api.settings.config import APISettings, BrowserCookiePolicy, get_api_settings
from backend_settings import BackendSettings
from devops_platform.application.interfaces.module import DeveloperPlatformModule
from devops_platform.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from devops_platform.application.resource_management.catalog.handler import ReadCatalogQueryHandler
from devops_platform.application.resource_management.catalog.query import ReadCatalog
from devops_platform.application.software_delivery.shared.models import WebhookResult
from identity.application.api_tokens.authenticate_api_token.handler import (
    AuthenticateApiTokenHandler,
)
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.interfaces.session_tokens import SessionTokenVerifier
from identity.domain.aggregates.api_token import ApiTokenAuthenticationDetails
from identity.infra.security.opaque_secrets import token_digest
from shared.application.interfaces.readiness import ReadinessProbe
from shared.authorization.credentials import RequestCredentials
from shared.authorization.interfaces import AuthorizationDecisionPort
from shared.authorization.models import AuthorizationDecision
from shared.db.settings import DatabaseSettings
from shared.result import Result


class RejectBrowserSessionTokens:
    def verify(self, token: str) -> bool:
        return False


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


def test_application_template_version_requires_literal_dots():
    with pytest.raises(ValidationError):
        ApplicationCreate.model_validate(
            {
                "name": "example",
                "environment_id": uuid4(),
                "template_id": "python-fastapi",
                "template_version": "1x0x0",
            }
        )


def test_deployment_response_includes_deleted_persisted_status():
    response = DeploymentView(
        id=uuid4(),
        application_id=uuid4(),
        image_digest="example-image",
        target_id="local",
        status="deleted",
        url=None,
        created_at=datetime.now(UTC),
    )
    assert response.model_dump(mode="json")["status"] == "deleted"


def test_liveness_and_openapi_do_not_connect_or_migrate():
    with TestClient(configured_app()) as client:
        assert client.get("/health/live").json() == {"status": "alive"}
        spec = client.get("/openapi.json").json()
        assert spec["paths"]["/api/v1/me"]["get"]["security"] == [{"HTTPBearer": []}]
        assert spec["paths"]["/api/v1/projects/{project_id}/resources"]["post"]["responses"]["202"]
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
        assert "Location" not in spec["paths"]["/api/v1/applications/{application_id}"]["get"][
            "responses"
        ]["200"].get("headers", {})
        assert (
            "Location"
            in spec["paths"]["/api/v1/applications/{application_id}/steps/{step_id}/retry"]["post"][
                "responses"
            ]["202"]["headers"]
        )
        assert client.get("/health/ready").status_code == 503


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
    monkeypatch.setenv("BACKEND_GITHUB_TOKEN", "")
    monkeypatch.setenv("BACKEND_GITHUB_WEBHOOK_SECRET", "")
    monkeypatch.setenv("API_METRICS_TOKEN", "")

    backend_settings = BackendSettings(token_pepper="required-test-pepper-" * 2)
    api_settings = APISettings()

    assert backend_settings.resource_key is None
    assert backend_settings.github_token is None
    assert backend_settings.github_webhook_secret is None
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
        response = client.get("/api/v1/me", headers={"Authorization": header} if header else {})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json()["request_id"] == response.headers["x-request-id"]
        assert response.headers["cache-control"] == "no-store"


def test_database_errors_do_not_echo_credentials_or_internals():
    backend_settings = BackendSettings(token_pepper="test-pepper-" * 4)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://private_user:private_password@localhost:1/private_db",
        database_connect_timeout=1,
    )
    with TestClient(create_app(backend_settings, database_settings=database_settings)) as client:
        response = client.get("/api/v1/me", headers={"Authorization": "Bearer " + "a" * 43})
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
    assert "database-password-secret" not in caplog.text


def test_github_webhook_stream_limit_preserves_raw_body_and_rejects_oversize():
    payload = b'{"action":"opened", "unicode":"caf\\u00e9"}'

    class RecordingPlatform:
        calls = []

        async def execute(self, message):
            self.calls.append(message)
            return Result.ok(WebhookResult(True, False, None))

    class WebhookProvider(Provider):
        def __init__(self, module):
            super().__init__()
            self.module = module

        @provide(scope=Scope.REQUEST)
        def platform(self) -> DeveloperPlatformModule:
            return self.module

    module = RecordingPlatform()
    container = make_async_container(WebhookProvider(module), FastapiProvider())
    with TestClient(create_app(container=container)) as client:
        exact = client.post(
            "/api/v1/webhooks/github",
            content=payload,
            headers={"Content-Type": "application/json"},
        )
        assert exact.status_code == 200
        assert module.calls[-1].raw_body == payload
        assert len(module.calls) == 1

        declared_oversize = client.post(
            "/api/v1/webhooks/github",
            content=b"x",
            headers={"Content-Length": str(1_048_577)},
        )
        assert declared_oversize.status_code == 413
        assert len(module.calls) == 1

        streamed_oversize = client.post(
            "/api/v1/webhooks/github",
            content=b"x" * 1_048_577,
            headers={"Transfer-Encoding": "chunked"},
        )
        assert streamed_oversize.status_code == 413
        assert len(module.calls) == 1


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


def test_http_transport_works_with_fake_application_ports():
    now = datetime.now(UTC)
    user, project, token_id = uuid4(), uuid4(), uuid4()

    class Reader:
        async def find_token_credential(self, digest):
            return ApiTokenAuthenticationDetails(
                token_id,
                user,
                project,
                "developer",
                ("catalog:read",),
                True,
                now + timedelta(hours=1),
                None,
            )

    class Hasher:
        def digest(self, token):
            return "synthetic-digest"

    class Transaction:
        async def run(self, action):
            return await action(Reader())

    class Ready:
        async def inspect(self):
            return "ready"

    class FakeIdentityQuery:
        async def query(self, message):
            assert isinstance(message, AuthenticateApiTokenQuery)
            return Result.ok(
                await AuthenticateApiTokenHandler(Transaction(), Hasher()).execute(
                    AuthenticateApiTokenQuery(token=message.token)
                )
            )

    class FakePlatformModule:
        async def query(self, message):
            assert isinstance(message, ReadCatalog)
            return Result.ok(
                await ReadCatalogQueryHandler(ApprovedPostgresCatalog()).execute(message)
            )

    class FakeCapabilities(Provider):
        @provide(scope=Scope.REQUEST)
        def credentials(self) -> RequestCredentials:
            return RequestCredentials()

        @provide(scope=Scope.REQUEST)
        def authenticate(self) -> IdentityModule:
            return FakeIdentityQuery()

        @provide(scope=Scope.REQUEST)
        def platform(self) -> DeveloperPlatformModule:
            return FakePlatformModule()

        @provide(scope=Scope.APP)
        def readiness(self) -> ReadinessProbe:
            return Ready()

        @provide(scope=Scope.APP)
        def authorization(self) -> AuthorizationDecisionPort:
            return AllowAuthorization()

        @provide(scope=Scope.APP)
        def session_tokens(self) -> SessionTokenVerifier:
            return RejectBrowserSessionTokens()

        @provide(scope=Scope.APP)
        def browser_cookie_policy(self) -> BrowserCookiePolicy:
            return BrowserCookiePolicy(False)

    container = make_async_container(FakeCapabilities(), FastapiProvider())
    with TestClient(create_app(container=container)) as client:
        headers = {"Authorization": "Bearer " + "x" * 43}
        me = client.get("/api/v1/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["project_id"] == str(project)
        assert me.headers["cache-control"] == "no-store"
        catalog = client.get(f"/api/v1/projects/{project}/catalog", headers=headers)
        assert catalog.json()["project_id"] == str(project)
        option = catalog.json()["templates"][0]
        assert option["requestable"] is False
        assert option["unavailable_reason"] == "provider_not_implemented"
        assert option["size"]["storage_enforcement"] == "reservation_only"
        assert client.get("/health/ready").status_code == 200
        assert (
            client.post(f"/api/v1/projects/{project}/catalog", headers=headers).status_code == 405
        )

    asyncio.run(container.close())
