"""Fresh, short transaction scopes for each durable worker phase."""

import re
import secrets
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, exists, or_, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hub.application.interfaces.resources import (
    DatabaseCredentials,
    DatabaseEndpoint,
    DeletionObservation,
    ProviderFailure,
    ProvisioningJob,
    ProvisioningQueue,
    ResourceCredentialCipher,
)
from hub.domain.errors import TransitionViolation
from hub.domain.resource_management.operation import OperationRetryPolicy, ResourceOperation
from hub.domain.resource_management.statuses import ResourceStatus
from hub.infra.persistence.models.resources import (
    Operation,
    ProviderOrphanRow,
    Reservation,
    Resource,
    ResourceSecret,
)
from hub.infra.persistence.outbox import enqueue_resource_operation
from hub.infra.persistence.repositories.resource import (
    SQLAlchemyResourceRepository,
)
from hub.infra.persistence.resource_mapping import (
    apply_resource_lifecycle,
    apply_resource_operation,
    resource_lifecycle_from_row,
    resource_operation_from_row,
)


def _set_resource_status(
    resource: Resource,
    target: ResourceStatus,
    *,
    failure_code: str | None = None,
    deletion_confirmed: bool = False,
    outstanding_provider_operations: bool = True,
) -> None:
    lifecycle = resource_lifecycle_from_row(resource).record_status(
        target,
        deletion_confirmed=deletion_confirmed,
        outstanding_provider_operations=outstanding_provider_operations,
    )
    if failure_code is not None:
        lifecycle = replace(
            lifecycle,
            resource=replace(lifecycle.resource, failure_code=failure_code),
        )
    apply_resource_lifecycle(resource, lifecycle)


class SqlAlchemyProvisioningQueue(ProvisioningQueue):
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        installation_id: UUID,
        cipher: ResourceCredentialCipher,
        key_id: str,
        retry_policy: OperationRetryPolicy,
    ) -> None:
        self.sessions = sessions
        self.installation_id = installation_id
        self.cipher = cipher
        self.key_id = key_id
        self.retry_policy = retry_policy

    async def claim(self, operation_id: UUID | None = None) -> ProvisioningJob | None:
        async with self.sessions() as session, session.begin():
            now = datetime.now(UTC)
            due = and_(
                Operation.next_attempt_at <= now,
                *(() if operation_id is None else (Operation.id == operation_id,)),
                or_(
                    Operation.status == "pending",
                    and_(Operation.status == "running", Operation.claim_expires_at <= now),
                ),
            )
            resource = await session.scalar(
                select(Resource)
                .where(
                    Resource.installation_id == self.installation_id,
                    exists(select(Operation.id).where(Operation.resource_id == Resource.id, due)),
                )
                .order_by(Resource.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if resource is None:
                return None
            operation = await session.scalar(
                select(Operation)
                .where(Operation.resource_id == resource.id, due)
                .order_by((Operation.action == "delete").desc(), Operation.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if operation is None:
                return None
            lifecycle = resource_lifecycle_from_row(resource)
            operation_state = resource_operation_from_row(operation)
            cancellation_reason = lifecycle.operation_cancellation_reason(
                operation_revision=operation_state.resource_revision, now=now
            )
            if operation.action != "delete" and cancellation_reason is not None:
                cancelled = operation_state.cancel(
                    now,
                    provider_outcome_uncertain=False if operation.attempts == 0 else None,
                )
                apply_resource_operation(operation, cancelled)
                await SQLAlchemyResourceRepository(session).mark_for_deletion(
                    resource,
                    cancellation_reason,
                    now,
                )
                return None
            stored = await session.get(ResourceSecret, resource.id)
            if operation.action == "provision" and stored is None:
                if not operation_state.can_initialize_credentials(resource_status=resource.status):
                    failed = operation_state.reject_before_execution(
                        now=now, error_code="credential_missing"
                    )
                    apply_resource_operation(operation, failed)
                    _set_resource_status(
                        resource, ResourceStatus.FAILED, failure_code="credential_missing"
                    )
                    return None
                credentials = DatabaseCredentials(
                    "u_" + resource.id.hex[:20],
                    "db_" + resource.id.hex[:20],
                    secrets.token_urlsafe(32),
                    secrets.token_urlsafe(32),
                )
                stored = ResourceSecret(
                    resource_id=resource.id,
                    key_id=self.key_id,
                    ciphertext=self.cipher.encrypt(resource.id, credentials),
                )
                session.add(stored)
            elif stored is not None:
                credentials = self.cipher.decrypt(resource.id, stored.ciphertext, stored.key_id)
            else:
                credentials = DatabaseCredentials("", "", "", "")
            claim_token = uuid4()
            claimed = operation_state.claim(
                token=claim_token, now=now, duration=timedelta(seconds=30)
            )
            apply_resource_operation(operation, claimed)
            if operation.action == "provision":
                _set_resource_status(resource, ResourceStatus.PROVISIONING)
            if operation.action == "delete":
                _set_resource_status(resource, ResourceStatus.DELETING)
            return ProvisioningJob(
                operation.id,
                resource.id,
                resource.installation_id,
                operation.resource_revision,
                claim_token,
                operation.action,
                int(resource.configuration.get("cpu_millis", 0)),
                int(resource.configuration.get("memory_bytes", 0)),
                credentials,
            )

    async def recoverable_operation_ids(self, limit: int = 100) -> tuple[tuple[UUID, int], ...]:
        """Return bounded due or lease-expired operations and their claim generation."""
        batch_size = min(max(limit, 1), 500)
        now = datetime.now(UTC)
        due = and_(
            Operation.next_attempt_at <= now,
            or_(
                Operation.status == "pending",
                and_(Operation.status == "running", Operation.claim_expires_at <= now),
            ),
        )
        async with self.sessions() as session:
            rows = await session.execute(
                select(Operation.id, Operation.attempts)
                .join(Resource, Operation.resource_id == Resource.id)
                .where(Resource.installation_id == self.installation_id, due)
                .order_by(Operation.next_attempt_at, Operation.id)
                .limit(batch_size)
            )
            return tuple((operation_id, int(attempts)) for operation_id, attempts in rows)

    async def heartbeat(self, job: ProvisioningJob) -> bool:
        async with self.sessions() as session, session.begin():
            now = datetime.now(UTC)
            operation = await session.scalar(
                select(Operation)
                .where(
                    Operation.id == job.operation_id,
                    Operation.claim_token == job.claim_token,
                    Operation.status == "running",
                    Operation.claim_expires_at > now,
                )
                .with_for_update()
            )
            if operation is None:
                return False
            try:
                renewed = resource_operation_from_row(operation).heartbeat(
                    token=job.claim_token, now=now, duration=timedelta(seconds=30)
                )
            except TransitionViolation:
                return False
            apply_resource_operation(operation, renewed)
            return True

    async def _locked(
        self, session: AsyncSession, job: ProvisioningJob
    ) -> tuple[Resource | None, Operation | None]:
        resource = await session.scalar(
            select(Resource)
            .where(Resource.id == job.resource_id, Resource.installation_id == self.installation_id)
            .with_for_update()
        )
        operation = await session.get(Operation, job.operation_id)
        if (
            resource is None
            or operation is None
            or operation.resource_id != job.resource_id
            or operation.claim_token != job.claim_token
            or operation.status != "running"
        ):
            return None, None
        if operation.claim_expires_at is None or operation.claim_expires_at <= datetime.now(UTC):
            return None, None
        return resource, operation

    async def should_execute(self, job: ProvisioningJob) -> bool:
        async with self.sessions() as session, session.begin():
            resource, operation = await self._locked(session, job)
            if resource is None:
                return False
            assert operation is not None
            now = datetime.now(UTC)
            lifecycle = resource_lifecycle_from_row(resource)
            cancellation_reason = lifecycle.operation_cancellation_reason(
                operation_revision=job.generation, now=now
            )
            if job.action != "delete" and cancellation_reason is not None:
                cancelled = resource_operation_from_row(operation).cancel(now)
                apply_resource_operation(operation, cancelled)
                await SQLAlchemyResourceRepository(session).mark_for_deletion(
                    resource,
                    cancellation_reason,
                    now,
                )
                return False
            return resource.generation == job.generation and (
                job.action == "delete" or cancellation_reason is None
            )

    async def ready(self, job: ProvisioningJob, endpoint: DatabaseEndpoint) -> None:
        async with self.sessions() as session, session.begin():
            resource, operation = await self._locked(session, job)
            if resource is None:
                return
            assert operation is not None
            now = datetime.now(UTC)
            operation.provider_outcome_uncertain = False
            cancellation_reason = resource_lifecycle_from_row(
                resource
            ).operation_cancellation_reason(operation_revision=job.generation, now=now)
            if cancellation_reason is not None:
                cancelled = resource_operation_from_row(operation).cancel(now)
                apply_resource_operation(operation, cancelled)
                await SQLAlchemyResourceRepository(session).mark_for_deletion(
                    resource,
                    cancellation_reason,
                    now,
                )
                return
            _set_resource_status(resource, ResourceStatus.READY)
            resource.failure_code = None
            resource.provider_id = f"dh-{resource.installation_id.hex[:8]}-{resource.id.hex}"
            resource.endpoint = {"host": endpoint.host, "port": endpoint.port}
            completed = resource_operation_from_row(operation).complete(now)
            apply_resource_operation(operation, completed)

    async def deleted(self, job: ProvisioningJob, observation: DeletionObservation) -> None:
        async with self.sessions() as session, session.begin():
            resource, operation = await self._locked(session, job)
            if resource is None:
                return
            assert operation is not None
            now = datetime.now(UTC)
            if resource.generation != job.generation:
                return
            pending = list(
                await session.scalars(
                    select(Operation).where(
                        Operation.resource_id == resource.id,
                        Operation.action == "provision",
                        Operation.id != operation.id,
                    )
                )
            )
            if observation.observed_owned_object:
                for previous in pending:
                    if previous.status in {"pending", "running"}:
                        cancelled = resource_operation_from_row(previous).cancel(
                            now, provider_outcome_uncertain=False
                        )
                        apply_resource_operation(previous, cancelled)
            uncertain = any(previous.provider_outcome_uncertain for previous in pending)
            if not observation.absent or uncertain:
                failure_code = "provider_outcome_unknown" if uncertain else "cleanup_incomplete"
                deferred = resource_operation_from_row(operation).defer(
                    now=now, delay=timedelta(seconds=15), error_code=failure_code
                )
                apply_resource_operation(operation, deferred)
                _set_resource_status(
                    resource, ResourceStatus.CLEANUP_FAILED, failure_code=failure_code
                )
                await enqueue_resource_operation(session, operation.id, operation.next_attempt_at)
                return
            completed = resource_operation_from_row(operation).complete(now)
            apply_resource_operation(operation, completed)
            _set_resource_status(
                resource,
                ResourceStatus.DELETED,
                deletion_confirmed=True,
                outstanding_provider_operations=False,
            )
            resource.deleted_at = now
            resource.endpoint = None
            reservation = await session.get(Reservation, resource.id)
            if reservation is not None and reservation.released_at is None:
                reservation.released_at = now
            await session.execute(
                delete(ResourceSecret).where(ResourceSecret.resource_id == resource.id)
            )

    async def failed(self, job: ProvisioningJob, error: ProviderFailure) -> None:
        async with self.sessions() as session, session.begin():
            resource, operation = await self._locked(session, job)
            if resource is None:
                return
            assert operation is not None
            now = datetime.now(UTC)
            if resource.generation != job.generation:
                cancelled = resource_operation_from_row(operation).cancel(now)
                apply_resource_operation(operation, cancelled)
                # Keep the uncertainty marker: deletion must observe the provider before
                # releasing this resource's quota or credentials.
                return
            code = error.code if re.fullmatch("[a-z_]{1,80}", error.code) else "provider_failure"
            failed = resource_operation_from_row(operation).fail(
                now=now,
                error_code=code,
                uncertain=error.uncertain,
                retry_policy=self.retry_policy,
            )
            apply_resource_operation(operation, failed)
            if job.action == "reconcile":
                _set_resource_status(resource, ResourceStatus.FAILED, failure_code=code)
            elif job.action == "delete":
                _set_resource_status(resource, ResourceStatus.CLEANUP_FAILED, failure_code=code)
                if operation.status == "pending":
                    await enqueue_resource_operation(
                        session, operation.id, operation.next_attempt_at
                    )
            elif operation.status == "pending":
                await enqueue_resource_operation(session, operation.id, operation.next_attempt_at)
            else:
                _set_resource_status(resource, ResourceStatus.FAILED, failure_code=code)
                await SQLAlchemyResourceRepository(session).mark_for_deletion(
                    resource, "provision_failed", now
                )

    async def sweep(self) -> None:
        async with self.sessions() as session, session.begin():
            now = datetime.now(UTC)
            resources = list(
                await session.scalars(
                    select(Resource)
                    .where(
                        Resource.installation_id == self.installation_id,
                        Resource.desired_state == "running",
                        Resource.expires_at <= now,
                    )
                    .with_for_update(skip_locked=True)
                    .limit(100)
                )
            )
            for resource in resources:
                await SQLAlchemyResourceRepository(session).mark_for_deletion(
                    resource, "expired", now
                )

    async def reconcile(self, resource_ids: tuple[UUID, ...]) -> None:
        async with self.sessions() as session, session.begin():
            now = datetime.now(UTC)
            # Read the complete ledger ID set independently from row locking. A resource
            # skipped because another worker owns its lock is known, not a provider orphan.
            known_ids = set(
                await session.scalars(
                    select(Resource.id).where(Resource.installation_id == self.installation_id)
                )
            )
            known = {
                row.id: row
                for row in await session.scalars(
                    select(Resource)
                    .where(Resource.installation_id == self.installation_id)
                    .with_for_update(skip_locked=True)
                )
            }
            for resource_id in resource_ids:
                if resource_id not in known_ids:
                    orphan = await session.get(ProviderOrphanRow, resource_id)
                    if orphan is None:
                        session.add(
                            ProviderOrphanRow(
                                resource_id=resource_id,
                                installation_id=self.installation_id,
                                last_seen_at=now,
                            )
                        )
                    else:
                        orphan.last_seen_at = now
                    continue
                if resource_id not in known:
                    # Its row was locked by another worker; defer this observation.
                    continue
                resource = known[resource_id]
                current_lifecycle = resource_lifecycle_from_row(resource)
                lifecycle = current_lifecycle.reopen_cleanup()
                if lifecycle != current_lifecycle:
                    apply_resource_lifecycle(resource, lifecycle)
                    await SQLAlchemyResourceRepository(session).mark_for_deletion(
                        resource, "requested", now
                    )
            for resource in known.values():
                lifecycle = resource_lifecycle_from_row(resource)
                if not lifecycle.can_reconcile:
                    continue
                reconcile_operation = await session.scalar(
                    select(Operation).where(
                        Operation.resource_id == resource.id,
                        Operation.resource_revision == resource.generation,
                        Operation.action == "reconcile",
                    )
                )
                if reconcile_operation is None:
                    requested = ResourceOperation.reconciliation_requested(
                        operation_id=uuid4(),
                        resource_id=resource.id,
                        revision=resource.generation,
                        now=now,
                    )
                    reconcile_operation = Operation(
                        id=requested.id,
                        resource_id=requested.resource_id,
                        resource_revision=requested.resource_revision,
                        action=requested.action,
                        status=requested.status,
                        attempts=requested.attempts,
                        next_attempt_at=requested.next_attempt_at,
                        deadline_at=requested.deadline_at,
                    )
                    session.add(reconcile_operation)
                    await enqueue_resource_operation(session, reconcile_operation.id, now)
                elif reconcile_operation.status in {"succeeded", "failed"}:
                    requeued = resource_operation_from_row(
                        reconcile_operation
                    ).requeue_reconciliation(now)
                    apply_resource_operation(reconcile_operation, requeued)
                    await enqueue_resource_operation(session, reconcile_operation.id, now)


class PostgresResourceEffectGuard:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    @asynccontextmanager
    async def __call__(self, resource_id: UUID) -> AsyncGenerator[bool, None]:
        key = resource_id.int % (2**63 - 1)
        async with self.engine.connect() as connection:
            # Keep the session-level advisory lock on a one-off connection instead
            # of returning it to the worker's application pool after the effect.
            await connection.run_sync(lambda sync_connection: sync_connection.detach())
            acquired = await connection.scalar(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
            )
            await connection.commit()
            try:
                yield bool(acquired)
            finally:
                if acquired:
                    try:
                        await connection.execute(
                            text("SELECT pg_advisory_unlock(:key)"), {"key": key}
                        )
                        await connection.commit()
                    except BaseException:
                        await connection.invalidate()
                        raise
