"""Durable resource operation behavior and retry policy."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from hub.domain.errors import DomainError, TransitionViolation

OperationAction = Literal["provision", "delete", "reconcile"]
OperationStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]


@dataclass(frozen=True, slots=True)
class DeletionResolution:
    operation: "ResourceOperation"
    confirmed: bool
    error_code: str | None


@dataclass(frozen=True, slots=True)
class ResourceOperation:
    id: UUID
    resource_id: UUID
    resource_generation: int
    action: OperationAction
    status: OperationStatus
    attempts: int
    next_attempt_at: datetime
    deadline_at: datetime
    claim_token: UUID | None = None
    claim_expires_at: datetime | None = None
    heartbeat_at: datetime | None = None
    provider_outcome_uncertain: bool = False
    error_code: str | None = None
    completed_at: datetime | None = None

    @classmethod
    def deletion_requested(
        cls, *, operation_id: UUID, resource_id: UUID, generation: int, now: datetime
    ) -> "ResourceOperation":
        return cls(
            id=operation_id,
            resource_id=resource_id,
            resource_generation=generation,
            action="delete",
            status="pending",
            attempts=0,
            next_attempt_at=now,
            deadline_at=now + timedelta(days=1),
        )

    @classmethod
    def provisioning_requested(
        cls, *, operation_id: UUID, resource_id: UUID, generation: int, now: datetime
    ) -> "ResourceOperation":
        return cls(
            id=operation_id,
            resource_id=resource_id,
            resource_generation=generation,
            action="provision",
            status="pending",
            attempts=0,
            next_attempt_at=now,
            deadline_at=now + timedelta(minutes=5),
        )

    @classmethod
    def reconciliation_requested(
        cls, *, operation_id: UUID, resource_id: UUID, generation: int, now: datetime
    ) -> "ResourceOperation":
        return cls(
            id=operation_id,
            resource_id=resource_id,
            resource_generation=generation,
            action="reconcile",
            status="pending",
            attempts=0,
            next_attempt_at=now,
            deadline_at=now + timedelta(minutes=5),
        )

    def __post_init__(self) -> None:
        if self.resource_generation < 1 or self.attempts < 0:
            raise DomainError("Operation revision and attempt count are invalid.")
        if self.next_attempt_at.tzinfo is None or self.deadline_at.tzinfo is None:
            raise DomainError("Operation times must be timezone-aware.")
        if self.status == "running" and self.claim_token is None:
            raise DomainError("A running operation requires a claim token.")

    def is_due(self, now: datetime) -> bool:
        if now.tzinfo is None:
            raise DomainError("Current time must be timezone-aware.")
        if self.status == "pending":
            return self.next_attempt_at <= now
        return (
            self.status == "running"
            and self.claim_expires_at is not None
            and self.claim_expires_at <= now
        )

    def can_initialize_credentials(self, *, resource_status: str) -> bool:
        return (
            self.action == "provision"
            and self.attempts == 0
            and resource_status in {"pending", "provisioning"}
        )

    def requeue_reconciliation(self, now: datetime) -> "ResourceOperation":
        if self.action != "reconcile" or self.status not in {"succeeded", "failed"}:
            raise TransitionViolation("Only a completed reconciliation can be requeued.")
        return replace(
            self,
            status="pending",
            next_attempt_at=now,
            deadline_at=now + timedelta(minutes=5),
            error_code=None,
            completed_at=None,
        )

    def claim(self, *, token: UUID, now: datetime, duration: timedelta) -> "ResourceOperation":
        if duration <= timedelta(0) or not self.is_due(now):
            raise TransitionViolation("Operation is not due for execution.")
        return replace(
            self,
            status="running",
            attempts=self.attempts + 1,
            claim_token=token,
            claim_expires_at=now + duration,
            heartbeat_at=now,
            provider_outcome_uncertain=(
                True if self.action in {"provision", "delete"} else self.provider_outcome_uncertain
            ),
            completed_at=None,
        )

    def heartbeat(self, *, token: UUID, now: datetime, duration: timedelta) -> "ResourceOperation":
        if (
            duration <= timedelta(0)
            or self.status != "running"
            or self.claim_token != token
            or self.claim_expires_at is None
            or self.claim_expires_at <= now
        ):
            raise TransitionViolation("Operation claim is no longer active.")
        return replace(self, heartbeat_at=now, claim_expires_at=now + duration)

    def complete(self, now: datetime) -> "ResourceOperation":
        if self.status != "running":
            raise TransitionViolation("Only a running operation can complete.")
        return replace(
            self,
            status="succeeded",
            provider_outcome_uncertain=False,
            completed_at=now,
            error_code=None,
        )

    def reject_before_execution(self, *, now: datetime, error_code: str) -> "ResourceOperation":
        if self.status not in {"pending", "running"}:
            raise TransitionViolation("Only a pending operation can be rejected before execution.")
        return replace(
            self,
            status="failed",
            error_code=error_code,
            completed_at=now,
        )

    def defer(self, *, now: datetime, delay: timedelta, error_code: str) -> "ResourceOperation":
        if self.status != "running" or delay <= timedelta(0):
            raise TransitionViolation("Only a running operation can be deferred.")
        return replace(
            self,
            status="pending",
            next_attempt_at=now + delay,
            error_code=error_code,
            completed_at=None,
        )

    def resolve_deletion(
        self,
        *,
        now: datetime,
        provider_absent: bool,
        outstanding_provider_operation: bool,
    ) -> DeletionResolution:
        if self.action != "delete" or self.status != "running":
            raise TransitionViolation("Only a running deletion can resolve provider cleanup.")
        if provider_absent and not outstanding_provider_operation:
            return DeletionResolution(self.complete(now), True, None)
        error_code = (
            "provider_outcome_unknown" if outstanding_provider_operation else "cleanup_incomplete"
        )
        return DeletionResolution(
            self.defer(now=now, delay=timedelta(seconds=15), error_code=error_code),
            False,
            error_code,
        )

    def cancel(
        self, now: datetime, *, provider_outcome_uncertain: bool | None = None
    ) -> "ResourceOperation":
        if self.status in {"succeeded", "failed", "cancelled"}:
            return self
        uncertain = (
            self.provider_outcome_uncertain
            if provider_outcome_uncertain is None
            else provider_outcome_uncertain
        )
        return replace(
            self,
            status="cancelled",
            provider_outcome_uncertain=uncertain,
            completed_at=now,
        )

    def requeue(self, now: datetime) -> "ResourceOperation":
        if self.status not in {"failed", "cancelled"}:
            raise TransitionViolation("Only a failed or cancelled operation can be requeued.")
        return replace(
            self,
            status="pending",
            next_attempt_at=now,
            claim_token=None,
            claim_expires_at=None,
            heartbeat_at=None,
            error_code=None,
            completed_at=None,
        )

    def fail(
        self,
        *,
        now: datetime,
        error_code: str,
        uncertain: bool,
        retry_policy: "OperationRetryPolicy",
    ) -> "ResourceOperation":
        if self.status != "running":
            raise TransitionViolation("Only a running operation can fail.")
        return retry_policy.after_failure(self, now, error_code, uncertain)


@dataclass(frozen=True, slots=True)
class OperationRetryPolicy:
    """Retry schedule for durable provider work, independent of persistence."""

    provision_max_attempts: int = 5
    provision_max_delay_seconds: int = 30
    deletion_max_delay_seconds: int = 60

    def __post_init__(self) -> None:
        if (
            min(
                self.provision_max_attempts,
                self.provision_max_delay_seconds,
                self.deletion_max_delay_seconds,
            )
            < 1
        ):
            raise DomainError("Operation retry policy values must be positive.")

    def after_failure(
        self, operation: ResourceOperation, now: datetime, error_code: str, uncertain: bool
    ) -> ResourceOperation:
        if operation.action == "reconcile":
            retry, delay = False, 0
        elif operation.action == "delete":
            retry = True
            delay = min(self.deletion_max_delay_seconds, 2 ** min(operation.attempts, 5))
        else:
            retry = operation.attempts < self.provision_max_attempts and now < operation.deadline_at
            delay = min(self.provision_max_delay_seconds, 2**operation.attempts)
        return replace(
            operation,
            status="pending" if retry else "failed",
            next_attempt_at=now + timedelta(seconds=delay) if retry else operation.next_attempt_at,
            provider_outcome_uncertain=operation.provider_outcome_uncertain or uncertain,
            error_code=error_code,
            completed_at=None if retry else now,
        )


@dataclass(frozen=True, slots=True)
class AcceptedResourceRequest:
    resource_id: UUID
    operation_id: UUID
    status: OperationStatus = "pending"
