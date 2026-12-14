from uuid import uuid4

import pytest

from hub.domain.delivery.specification import (
    ApplicationHealthCheck,
    ApplicationResources,
    DeploymentSpecification,
)
from hub.domain.errors import DomainError
from hub.domain.services.service import Service


def specification(*, port: int = 8000) -> DeploymentSpecification:
    return DeploymentSpecification(
        service_name="api",
        dockerfile="Dockerfile",
        build_context=".",
        port=port,
        health_check=ApplicationHealthCheck("/health"),
        resources=ApplicationResources(cpu_millis=500, memory_bytes=512 * 1024 * 1024),
        dependencies=(),
        environment=(),
        preview_enabled=False,
        preview_lifetime_hours=None,
        target_id="local",
    )


def test_service_revisions_configuration_without_changing_identity() -> None:
    service = Service(uuid4(), uuid4(), uuid4(), 1, specification())

    revised = service.revise(
        source_repository_id=service.source_repository_id,
        specification=specification(port=8080),
    )

    assert revised.id == service.id
    assert revised.project_id == service.project_id
    assert revised.configuration_revision == 2
    assert service.configuration_revision == 1


def test_service_revision_is_stable_when_configuration_is_unchanged() -> None:
    service = Service(uuid4(), uuid4(), uuid4(), 1, specification())

    assert (
        service.revise(
            source_repository_id=service.source_repository_id,
            specification=service.specification,
        )
        is service
    )


def test_accepted_service_configuration_remains_pinned_after_revision() -> None:
    service = Service(uuid4(), uuid4(), uuid4(), 1, specification())
    accepted = service.accept_configuration()

    revised = service.revise(
        source_repository_id=service.source_repository_id,
        specification=specification(port=8080),
    )

    assert accepted.revision == 1
    assert accepted.specification.port == 8000
    assert revised.accept_configuration().revision == 2


def test_service_requires_valid_existing_deployment_specification() -> None:
    with pytest.raises(DomainError, match="identities"):
        Service(uuid4(), uuid4(), "repository", 1, specification())  # type: ignore[arg-type]
