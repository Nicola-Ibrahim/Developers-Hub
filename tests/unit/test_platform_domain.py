from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from hub.domain.errors import DomainError, InvalidProjectRole
from hub.domain.projects.environment import EnvironmentName
from hub.domain.projects.membership import ProjectMembership, ProjectMembershipPolicy, ProjectRole
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.domain.resources.capacity import Capacity, ResourceAdmission
from hub.domain.resources.resource import (
    DesiredState,
    Resource,
    ResourceName,
    ResourceRevision,
    ResourceStatus,
)
from hub.domain.resources.specification import ResourceSpecification


def test_membership_role_change_preserves_identity_and_validates_role() -> None:
    membership = ProjectMembership(uuid4(), uuid4(), ProjectRole("developer"))
    updated = ProjectMembership(membership.user_id, membership.project_id, ProjectRole("admin"))
    assert (updated.user_id, updated.project_id) == (membership.user_id, membership.project_id)
    assert updated.role.value == "admin"
    assert membership.role.value == "developer"

    with pytest.raises(InvalidProjectRole):
        ProjectRole("owner")


def test_project_membership_change_preserves_admin_and_disallows_self_demotion() -> None:
    actor, member = uuid4(), uuid4()
    with pytest.raises(DomainError, match="retain at least one"):
        ProjectMembershipPolicy(1).require_membership_change(
            actor_id=actor,
            member_id=member,
            current_role=ProjectRole("admin"),
            role=None,
        )
    ProjectMembershipPolicy(2).require_membership_change(
        actor_id=actor,
        member_id=member,
        current_role=ProjectRole("admin"),
        role=None,
    )
    with pytest.raises(DomainError, match="Ask another"):
        ProjectMembershipPolicy(2).require_membership_change(
            actor_id=actor,
            member_id=actor,
            current_role=ProjectRole("admin"),
            role=ProjectRole("developer"),
        )


def test_project_policy_allows_user_deactivation_only_with_another_active_admin() -> None:
    with pytest.raises(DomainError, match="retain at least one"):
        ProjectMembershipPolicy(1).require_user_deactivation(removing_admin=True)
    ProjectMembershipPolicy(2).require_user_deactivation(removing_admin=True)
    ProjectMembershipPolicy(0).require_user_deactivation(removing_admin=False)


def test_project_factory_builds_valid_unique_environments() -> None:
    project_id = uuid4()
    project = Project.register(
        project_id=project_id,
        name=ProjectName("developers-hub"),
        owning_team_id=uuid4(),
        owning_team_name=TeamName("platform"),
        environment_names=(EnvironmentName("dev"), EnvironmentName("prod")),
        environment_ids=(uuid4(), uuid4()),
    )
    assert project.configured
    assert {environment.name.value for environment in project.environments} == {"dev", "prod"}
    assert all(environment.project_id == project_id for environment in project.environments)
    with pytest.raises(DomainError, match="unique"):
        Project.register(
            project_id=project_id,
            name=ProjectName("developers-hub"),
            owning_team_id=uuid4(),
            owning_team_name=TeamName("platform"),
            environment_names=(EnvironmentName("dev"), EnvironmentName("dev")),
            environment_ids=(uuid4(), uuid4()),
        )


def _resource(now: datetime) -> Resource:
    return Resource.request(
        resource_id=uuid4(),
        project_id=uuid4(),
        environment_id=uuid4(),
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName(" feature-db "),
        specification=ResourceSpecification("postgres", "16", "local", "small"),
        now=now,
        ttl_seconds=1800,
        max_lifetime_seconds=7200,
    )


def test_resource_request_normalizes_name_and_owns_initial_lifecycle() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)

    lifecycle = _resource(now)

    assert lifecycle.name.value == "feature-db"
    assert lifecycle.status is ResourceStatus.PENDING
    assert lifecycle.desired_state is DesiredState.RUNNING
    assert lifecycle.lease.expires_at == now + timedelta(minutes=30)


def test_resource_rejects_invalid_revision_and_untyped_lifecycle_state() -> None:
    resource = _resource(datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(DomainError, match="revision and generation"):
        replace(resource, revision=True)
    with pytest.raises(DomainError, match="lifecycle state"):
        replace(resource, status="ready")


def test_resource_lease_preserves_accepted_catalog_lifetime() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    resource = Resource.request(
        resource_id=uuid4(),
        project_id=uuid4(),
        environment_id=uuid4(),
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName("short-lived-db"),
        specification=ResourceSpecification("postgres", "16", "local", "small"),
        now=now,
        ttl_seconds=900,
        max_lifetime_seconds=900,
    )
    assert resource.lease.expires_at == now + timedelta(seconds=900)


def test_resource_renewal_is_revision_fenced_and_deletion_is_idempotent() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _resource(now)

    with pytest.raises(DomainError, match="revision"):
        lifecycle.renew(
            expected_revision=ResourceRevision(2),
            requested_expiry=now + timedelta(hours=1),
            now=now,
        )

    deleting = lifecycle.request_deletion()
    assert deleting.status is ResourceStatus.DELETING
    assert deleting.request_deletion() == deleting
    assert not lifecycle.lease_expired(now)
    assert lifecycle.requires_deletion(lifecycle.lease.expires_at)
    deleted = replace(
        lifecycle,
        desired_state=DesiredState.DELETED,
        status=ResourceStatus.DELETED,
    )
    reopened = deleted.reopen_cleanup()
    assert reopened.status is ResourceStatus.DELETING
    assert reopened.generation == deleted.generation + 1


def test_deletion_plan_creates_reuses_and_requeues_durable_operation() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _resource(now)

    deleting, operation, enqueue = lifecycle.request_deletion_operation(
        None, operation_id=uuid4(), now=now
    )
    assert enqueue
    assert operation.resource_generation == deleting.generation

    repeated, existing, enqueue = deleting.request_deletion_operation(
        operation, operation_id=uuid4(), now=now + timedelta(seconds=1)
    )
    assert not enqueue
    assert repeated == deleting
    assert existing == operation

    failed = replace(operation, status="failed", completed_at=now)
    retried, requeued, enqueue = deleting.request_deletion_operation(
        failed, operation_id=uuid4(), now=now + timedelta(seconds=2)
    )
    assert enqueue
    assert retried == deleting
    assert requeued.status == "pending"


def test_reconciliation_work_requires_ready_lifecycle_and_requeues_completed_run() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle = _resource(now)
    assert lifecycle.request_reconciliation(None, operation_id=uuid4(), now=now) is None

    ready = replace(
        lifecycle,
        status=ResourceStatus.READY,
    )
    requested = ready.request_reconciliation(None, operation_id=uuid4(), now=now)
    assert requested is not None
    assert requested.action == "reconcile"

    completed = replace(requested, status="succeeded", completed_at=now)
    requeued = ready.request_reconciliation(
        completed, operation_id=uuid4(), now=now + timedelta(seconds=1)
    )
    assert requeued is not None
    assert requeued.id == completed.id
    assert requeued.status == "pending"


def test_resource_admission_rejects_capacity_overrun() -> None:
    with pytest.raises(DomainError, match="quota"):
        Capacity(2, 500, 1024, 2048).require_available(
            Capacity(2, 1000, 2048, 4096), Capacity(1, 100, 256, 512)
        )


def test_locked_resource_admission_checks_project_and_target_capacity() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    admission = ResourceAdmission(
        uuid4(),
        uuid4(),
        "local",
        Capacity(1, 250, 512, 1024),
        Capacity(3, 2000, 2048, 4096),
        Capacity(4, 1000, 2048, 4096),
        Capacity(5, 2000, 4096, 8192),
        now,
    )
    requested = Resource.request(
        resource_id=uuid4(),
        project_id=admission.project_id,
        environment_id=admission.environment_id,
        owner_id=uuid4(),
        installation_id=uuid4(),
        name=ResourceName("requested-db"),
        specification=ResourceSpecification(
            "postgres", "16", admission.target_id, "small", 250, 512, 1024
        ),
        now=now,
        ttl_seconds=3600,
        max_lifetime_seconds=7200,
    )
    admission.require_admissible(requested)
    too_large = replace(
        requested,
        specification=ResourceSpecification(
            "postgres", "16", admission.target_id, "large", 2000, 1, 1
        ),
    )
    with pytest.raises(DomainError, match="quota"):
        admission.require_admissible(too_large)
