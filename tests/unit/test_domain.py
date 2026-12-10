import unittest
from datetime import UTC, datetime, timedelta

from hub.domain.errors import DomainError, LeaseViolation, TransitionViolation
from hub.domain.resources.lease import ResourceLease
from hub.domain.resources.resource import (
    DeletionReason,
    DesiredState,
    ResourceStatus,
    transition_status,
)


class ResourceLeaseTests(unittest.TestCase):
    def test_lease_uses_accepted_catalog_limit_for_its_lifetime(self) -> None:
        started = datetime(2026, 10, 31, 12, 0, tzinfo=UTC)
        lease = ResourceLease.start(started, ttl_seconds=900, max_lifetime_seconds=900)
        self.assertEqual(lease.expires_at, started + timedelta(seconds=900))
        with self.assertRaises(LeaseViolation):
            ResourceLease.start(started, ttl_seconds=901, max_lifetime_seconds=900)

    def test_renewal_enforces_accepted_maximum_and_active_lease(self) -> None:
        started = datetime(2026, 10, 31, 12, 0, tzinfo=UTC)
        lease = ResourceLease.start(started, ttl_seconds=3600, max_lifetime_seconds=7200)
        renewed = lease.renew(started + timedelta(hours=2), now=started + timedelta(minutes=30))
        self.assertEqual(renewed.expires_at, started + timedelta(hours=2))
        with self.assertRaises(LeaseViolation):
            lease.renew(started + timedelta(hours=2, seconds=1), now=started)
        with self.assertRaises(LeaseViolation):
            lease.renew(started + timedelta(hours=2), now=started + timedelta(hours=1))

    def test_rebase_preserves_exact_duration_and_accepted_maximum(self) -> None:
        started = datetime(2026, 10, 31, 12, 0, 0, 100000, tzinfo=UTC)
        lease = ResourceLease(
            started,
            started + timedelta(seconds=900, microseconds=500000),
            1800,
        )
        accepted = started + timedelta(minutes=5)

        rebased = lease.rebase(accepted)

        self.assertEqual(rebased.created_at, accepted)
        self.assertEqual(
            rebased.expires_at - rebased.created_at,
            lease.expires_at - lease.created_at,
        )
        self.assertEqual(rebased.max_lifetime_seconds, 1800)

    def test_domain_errors_have_safe_stable_codes(self) -> None:
        self.assertIsInstance(LeaseViolation("safe message"), DomainError)
        self.assertEqual(LeaseViolation.code, "lease_violation")
        self.assertEqual(TransitionViolation.code, "invalid_resource_transition")


class ResourceTransitionTests(unittest.TestCase):
    def test_lifecycle_enums_match_contract(self) -> None:
        self.assertEqual(
            {status.value for status in ResourceStatus},
            {"pending", "provisioning", "ready", "failed", "deleting", "cleanup_failed", "deleted"},
        )
        self.assertEqual({state.value for state in DesiredState}, {"running", "deleted"})
        self.assertEqual(
            {reason.value for reason in DeletionReason},
            {"requested", "expired", "cancelled", "pr_closed", "provision_failed"},
        )

    def test_happy_path_and_cleanup_retry(self) -> None:
        self.assertEqual(
            transition_status(
                ResourceStatus.PENDING,
                ResourceStatus.PROVISIONING,
                desired_state=DesiredState.RUNNING,
            ),
            ResourceStatus.PROVISIONING,
        )
        self.assertEqual(
            transition_status(
                ResourceStatus.PROVISIONING,
                ResourceStatus.READY,
                desired_state=DesiredState.RUNNING,
            ),
            ResourceStatus.READY,
        )
        self.assertEqual(
            transition_status(
                ResourceStatus.READY, ResourceStatus.DELETING, desired_state=DesiredState.DELETED
            ),
            ResourceStatus.DELETING,
        )
        self.assertEqual(
            transition_status(
                ResourceStatus.DELETING,
                ResourceStatus.CLEANUP_FAILED,
                desired_state=DesiredState.DELETED,
            ),
            ResourceStatus.CLEANUP_FAILED,
        )
        self.assertEqual(
            transition_status(
                ResourceStatus.CLEANUP_FAILED,
                ResourceStatus.DELETING,
                desired_state=DesiredState.DELETED,
            ),
            ResourceStatus.DELETING,
        )

    def test_deleted_requires_provider_confirmation(self) -> None:
        for kwargs in (
            {"deletion_confirmed": False, "outstanding_provider_operations": False},
            {"deletion_confirmed": True, "outstanding_provider_operations": True},
            {"deletion_confirmed": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(TransitionViolation):
                transition_status(
                    ResourceStatus.DELETING,
                    ResourceStatus.DELETED,
                    desired_state=DesiredState.DELETED,
                    **kwargs,
                )
        self.assertEqual(
            transition_status(
                ResourceStatus.DELETING,
                ResourceStatus.DELETED,
                desired_state=DesiredState.DELETED,
                deletion_confirmed=True,
                outstanding_provider_operations=False,
            ),
            ResourceStatus.DELETED,
        )

    def test_deleted_requires_deleted_desired_state_even_if_already_deleted(self) -> None:
        for current in (ResourceStatus.DELETING, ResourceStatus.DELETED):
            with self.subTest(current=current), self.assertRaises(TransitionViolation):
                transition_status(
                    current,
                    ResourceStatus.DELETED,
                    desired_state=DesiredState.RUNNING,
                    deletion_confirmed=True,
                    outstanding_provider_operations=False,
                )

    def test_same_state_does_not_bypass_deletion_intent(self) -> None:
        with self.assertRaises(TransitionViolation):
            transition_status(
                ResourceStatus.READY,
                ResourceStatus.READY,
                desired_state=DesiredState.DELETED,
            )

    def test_repeated_deleted_status_still_requires_external_resolution(self) -> None:
        with self.assertRaises(TransitionViolation):
            transition_status(
                ResourceStatus.DELETED,
                ResourceStatus.DELETED,
                desired_state=DesiredState.DELETED,
                deletion_confirmed=True,
            )

    def test_deleted_tombstone_can_reopen_cleanup_only(self) -> None:
        self.assertEqual(
            transition_status(
                ResourceStatus.DELETED, ResourceStatus.DELETING, desired_state=DesiredState.DELETED
            ),
            ResourceStatus.DELETING,
        )
        for target in (
            ResourceStatus.PROVISIONING,
            ResourceStatus.READY,
            ResourceStatus.PENDING,
            ResourceStatus.FAILED,
        ):
            with self.subTest(target=target), self.assertRaises(TransitionViolation):
                transition_status(
                    ResourceStatus.DELETED, target, desired_state=DesiredState.DELETED
                )

    def test_desired_deleted_resource_cannot_become_ready(self) -> None:
        with self.assertRaises(TransitionViolation):
            transition_status(
                ResourceStatus.PROVISIONING,
                ResourceStatus.READY,
                desired_state=DesiredState.DELETED,
            )

    def test_desired_deleted_resource_only_advances_through_cleanup(self) -> None:
        with self.assertRaises(TransitionViolation):
            transition_status(
                ResourceStatus.PENDING,
                ResourceStatus.FAILED,
                desired_state=DesiredState.DELETED,
            )

    def test_invalid_transitions_are_rejected(self) -> None:
        for current, target in (
            (ResourceStatus.PENDING, ResourceStatus.READY),
            (ResourceStatus.FAILED, ResourceStatus.READY),
            (ResourceStatus.CLEANUP_FAILED, ResourceStatus.DELETED),
        ):
            with (
                self.subTest(current=current, target=target),
                self.assertRaises(TransitionViolation),
            ):
                transition_status(current, target, desired_state=DesiredState.RUNNING)

    def test_repeating_current_status_is_idempotent(self) -> None:
        self.assertEqual(
            transition_status(
                ResourceStatus.READY, ResourceStatus.READY, desired_state=DesiredState.RUNNING
            ),
            ResourceStatus.READY,
        )
