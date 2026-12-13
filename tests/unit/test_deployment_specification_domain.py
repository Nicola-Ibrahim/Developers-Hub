from uuid import uuid4

import pytest

from hub.domain.delivery.specification import (
    ApplicationHealthCheck,
    ApplicationResources,
    DatabaseDependency,
    DeploymentSpecification,
    RuntimeVariable,
    SecretReference,
)
from hub.domain.errors import DomainError


def specification(**overrides):
    values = {
        "service_name": "web-api",
        "dockerfile": "services/api/Dockerfile",
        "build_context": "services/api",
        "port": 8000,
        "health_check": ApplicationHealthCheck("/health/ready"),
        "resources": ApplicationResources(cpu_millis=500, memory_bytes=536870912),
        "dependencies": (DatabaseDependency("postgres", "16"),),
        "environment": (
            RuntimeVariable("APP_MODE", public_value="preview"),
            RuntimeVariable("DATABASE_URL", secret_reference=SecretReference(uuid4())),
        ),
        "preview_enabled": True,
        "preview_lifetime_hours": 24,
        "target_id": "local",
    }
    values.update(overrides)
    return DeploymentSpecification(**values)


def test_deployment_specification_accepts_bounded_paths_and_opaque_secret_references():
    accepted = specification()

    assert accepted.port == 8000
    assert accepted.dependencies[0].version == "16"
    assert accepted.environment[1].secret_reference is not None


@pytest.mark.parametrize(
    "path",
    [
        "../Dockerfile",
        "/etc/passwd",
        "services\\api\\Dockerfile",
        "services/api/Dockerfile\nINJECTED",
        "services/api/Dockerfile:alternate",
    ],
)
def test_deployment_specification_rejects_traversal_absolute_and_windows_paths(path: str):
    with pytest.raises(DomainError, match="safe repository-relative"):
        specification(dockerfile=path)


def test_deployment_specification_rejects_dockerfile_outside_build_context():
    with pytest.raises(DomainError, match="inside its build context"):
        specification(dockerfile="Dockerfile")


@pytest.mark.parametrize(
    "path",
    [
        "//internal/health",
        "/health?admin=true",
        "/health#fragment",
        "/health with-space",
        "/health%2",
        "/health\x7f",
    ],
)
def test_deployment_specification_rejects_unsafe_health_check_path(path: str):
    with pytest.raises(DomainError, match="health-check path"):
        specification(health_check=ApplicationHealthCheck(path))


def test_deployment_specification_rejects_unsupported_dependency_and_invalid_variable():
    with pytest.raises(DomainError, match="dependency is unsupported"):
        specification(dependencies=(DatabaseDependency("mysql", "8"),))
    with pytest.raises(DomainError, match="immutable tuple"):
        specification(environment=("plaintext-secret",))


def test_runtime_variable_requires_exactly_one_value_source_and_hides_value_from_repr():
    with pytest.raises(DomainError, match="exactly one"):
        RuntimeVariable("SECRET_KEY")
    with pytest.raises(DomainError, match="exactly one"):
        RuntimeVariable(
            "SECRET_KEY", public_value="unsafe", secret_reference=SecretReference(uuid4())
        )
    value = RuntimeVariable("PUBLIC_MODE", public_value="preview")
    assert "preview" not in repr(value)


@pytest.mark.parametrize("ttl", [None, 0, 721, True])
def test_enabled_previews_require_a_bounded_lifetime(ttl: int | None):
    with pytest.raises(DomainError, match="lifetime from 1 to 720"):
        specification(preview_lifetime_hours=ttl)


def test_disabled_previews_cannot_keep_a_lifetime():
    with pytest.raises(DomainError, match="only valid when previews are enabled"):
        specification(preview_enabled=False)
