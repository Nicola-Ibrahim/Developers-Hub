"""The HTTP surface accepts browser sessions and publishes no personal-token API."""

from fastapi.testclient import TestClient

from api.app import create_app
from backend_settings import BackendSettings
from shared.db.settings import DatabaseSettings


def _app():
    return create_app(
        BackendSettings(token_pepper="unit-test-pepper-" * 3),
        database_settings=DatabaseSettings(
            database_url="postgresql+psycopg://localhost:1/devops_hub_test"
        ),
    )


def test_openapi_has_no_personal_token_or_bearer_auth_contract():
    with TestClient(_app()) as client:
        schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert "/api/v1/me/tokens" not in paths
    assert "/api/v1/me/tokens/{token_id}" not in paths
    assert "/api/v1/me/tokens/{token_id}/rotate" not in paths
    assert "/api/v1/me" not in paths
    assert "/api/v1/auth/project" not in paths
    assert "HTTPBearer" not in schema["components"].get("securitySchemes", {})
    assert "project_id" not in schema["components"]["schemas"]["LoginRequest"]["properties"]
    principal_properties = schema["components"]["schemas"]["BrowserPrincipalResponse"]["properties"]
    assert "project_id" not in principal_properties
    assert "memberships" not in principal_properties


def test_bearer_header_is_rejected_before_application_dispatch():
    with TestClient(_app()) as client:
        response = client.get(
            "/api/v1/me/profile", headers={"Authorization": "Bearer personal-token"}
        )
    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"
    assert "www-authenticate" not in response.headers


def test_missing_browser_session_is_unauthenticated():
    with TestClient(_app()) as client:
        response = client.get("/api/v1/me/profile")
    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"
