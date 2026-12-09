"""Aggregate persistence for resource requests and lifecycle transitions."""

from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.resources import (
    ResourceActivity,
    ResourceConnectionSecret,
    ResourceRepository,
    ResourceSnapshot,
)
from hub.application.resource_management.read_models import (
    OperationDetails,
    ResourceDetails,
)
from hub.application.shared.errors import (
    PlatformRequestError,
    ledger_unavailable,
    resource_not_found,
)
from hub.domain.resource_management.admission import ResourceAdmission
from hub.domain.resource_management.capacity import Capacity
from hub.domain.resource_management.idempotency_key import IdempotencyKey
from hub.domain.resource_management.operation import (
    AcceptedResourceRequest,
    OperationStatus,
    ResourceOperation,
)
from hub.domain.resource_management.resource_lifecycle import ResourceLifecycle
from hub.domain.resource_management.statuses import ResourceStatus
from hub.infra.persistence.models.project import ProjectEnvironmentRow
from hub.infra.persistence.models.project_access import ProjectRow
from hub.infra.persistence.models.resources import (
    IdempotencyRecord,
    Operation,
    QuotaBudget,
    Reservation,
    Resource,
    ResourceActivityRow,
    ResourceSecret,
)
from hub.infra.persistence.outbox import enqueue_resource_operation
from hub.infra.persistence.resource_mapping import (
    apply_resource_lifecycle,
    apply_resource_operation,
    resource_lifecycle_from_row,
    resource_operation_from_row,
)


def _snapshot(resource: Resource) -> ResourceSnapshot:
    return ResourceSnapshot(
        id=resource.id,
        project_id=resource.project_id,
        environment_id=resource.environment_id,
        owner_id=resource.owner_id,
        display_name=resource.display_name,
        template_id=resource.template_id,
        target_id=resource.target_id,
        size_id=resource.size_id,
        desired_state=resource.desired_state,
        status=resource.status,
        revision=resource.revision,
        created_at=resource.created_at,
        expires_at=resource.expires_at,
        failure_code=resource.failure_code,
    )


class SQLAlchemyResourceRepository(ResourceRepository):
    """Persist a resource aggregate and its atomic request/lifecycle writes."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def initialize_project_quota(self, project_id: UUID, capacity: Capacity) -> None:
        budget = await self._session.get(QuotaBudget, ("project", str(project_id)))
        if budget is None:
            self._session.add(
                QuotaBudget(
                    scope="project",
                    scope_id=str(project_id),
                    max_resources=capacity.resources,
                    max_cpu_millis=capacity.cpu_millis,
                    max_memory_bytes=capacity.memory_bytes,
                    max_storage_bytes=capacity.storage_bytes,
                )
            )
            await self._session.flush()

    async def replay_request(
        self, *, project_id: UUID, actor_id: UUID, key: IdempotencyKey, request_hash: str
    ) -> AcceptedResourceRequest | None:
        try:
            prior = await self._session.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.user_id == actor_id,
                    IdempotencyRecord.project_id == project_id,
                    IdempotencyRecord.route == "/api/v1/resources",
                    IdempotencyRecord.key == key.value,
                )
            )
            if prior is None:
                return None
            if prior.request_hash != request_hash:
                raise PlatformRequestError(
                    "idempotency_conflict",
                    "Idempotency key was already used for a different request",
                    409,
                )
            operation = await self._session.get(Operation, prior.operation_id)
            if operation is None:
                raise resource_not_found()
            return AcceptedResourceRequest(
                prior.resource_id,
                prior.operation_id,
                cast(OperationStatus, operation.status),
            )
        except PlatformRequestError:
            raise
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def load_lifecycle_for_update(
        self, *, project_id: UUID, resource_id: UUID, shared_lock: bool = False
    ) -> ResourceLifecycle:
        statement = select(Resource).where(
            Resource.id == resource_id, Resource.project_id == project_id
        )
        statement = (
            statement.with_for_update(read=True) if shared_lock else statement.with_for_update()
        )
        resource = await self._session.scalar(statement)
        if resource is None:
            raise resource_not_found()
        return resource_lifecycle_from_row(resource)

    async def current_time(self) -> datetime:
        now = await self._session.scalar(select(func.clock_timestamp()))
        assert isinstance(now, datetime)

        return now.astimezone(UTC)

    async def save_renewal(
        self, lifecycle: ResourceLifecycle, *, actor_id: UUID, now: datetime
    ) -> ResourceSnapshot:
        resource = await self._session.scalar(
            select(Resource)
            .where(
                Resource.id == lifecycle.resource.id,
                Resource.project_id == lifecycle.resource.project_id,
            )
            .with_for_update()
        )
        if resource is None:
            raise resource_not_found()
        apply_resource_lifecycle(resource, lifecycle)
        operation = await self._session.scalar(
            select(Operation)
            .where(Operation.resource_id == resource.id)
            .order_by(Operation.created_at)
            .limit(1)
        )
        if operation is not None:
            self._session.add(
                ResourceActivityRow(
                    actor_id=actor_id,
                    project_id=resource.project_id,
                    resource_id=resource.id,
                    operation_id=operation.id,
                    action="resource_renewed",
                    created_at=now,
                )
            )
        return _snapshot(resource)

    async def save_deletion(
        self, lifecycle: ResourceLifecycle, *, actor_id: UUID, now: datetime
    ) -> AcceptedResourceRequest:
        resource = await self._session.scalar(
            select(Resource)
            .where(
                Resource.id == lifecycle.resource.id,
                Resource.project_id == lifecycle.resource.project_id,
            )
            .with_for_update()
        )
        if resource is None:
            raise resource_not_found()
        apply_resource_lifecycle(resource, lifecycle)
        resource.deletion_reason = "requested"
        operation = await self.mark_for_deletion(resource, "requested", actor_id, now)
        return AcceptedResourceRequest(
            resource.id, operation.id, cast(OperationStatus, operation.status)
        )

    async def mark_for_deletion(
        self, resource: Resource, reason: str, actor_id: UUID | None, now: datetime
    ) -> Operation:
        lifecycle = resource_lifecycle_from_row(resource).request_deletion()
        apply_resource_lifecycle(resource, lifecycle)
        resource.deletion_reason = reason
        operation = await self._session.scalar(
            select(Operation).where(
                Operation.resource_id == resource.id,
                Operation.resource_revision == resource.generation,
                Operation.action == "delete",
            )
        )
        should_enqueue = False
        if operation is None:
            requested = ResourceOperation.deletion_requested(
                operation_id=uuid4(),
                resource_id=resource.id,
                revision=resource.generation,
                now=now,
            )
            operation = Operation(
                id=requested.id,
                resource_id=requested.resource_id,
                resource_revision=requested.resource_revision,
                action=requested.action,
                status=requested.status,
                attempts=requested.attempts,
                next_attempt_at=requested.next_attempt_at,
                deadline_at=requested.deadline_at,
                provider_outcome_uncertain=requested.provider_outcome_uncertain,
                created_at=now,
            )
            self._session.add(operation)
            await self._session.flush()
            should_enqueue = True
            self._session.add(
                ResourceActivityRow(
                    actor_id=actor_id,
                    project_id=resource.project_id,
                    resource_id=resource.id,
                    operation_id=operation.id,
                    action="resource_deletion_requested",
                    created_at=now,
                )
            )
        elif operation.status in {"failed", "cancelled"}:
            requeued = resource_operation_from_row(operation).requeue(now)
            apply_resource_operation(operation, requeued)
            should_enqueue = True
        if should_enqueue:
            await enqueue_resource_operation(self._session, operation.id, now)
        return operation

    async def connection(
        self, *, project_id: UUID, actor_id: UUID, resource_id: UUID, now: datetime
    ) -> ResourceConnectionSecret:
        resource = await self._session.scalar(
            select(Resource)
            .where(Resource.id == resource_id, Resource.project_id == project_id)
            .with_for_update(read=True)
        )
        if resource is None:
            raise resource_not_found()
        secret = await self._session.get(ResourceSecret, resource.id)
        if secret is None or resource.endpoint is None:
            raise PlatformRequestError(
                "resource_not_ready", "Resource access is not available", 409
            )
        operation = await self._session.scalar(
            select(Operation)
            .where(Operation.resource_id == resource.id)
            .order_by(Operation.created_at)
            .limit(1)
        )
        if operation is not None:
            self._session.add(
                ResourceActivityRow(
                    actor_id=actor_id,
                    project_id=resource.project_id,
                    resource_id=resource.id,
                    operation_id=operation.id,
                    action="resource_connection_accessed",
                    created_at=now,
                )
            )
        return ResourceConnectionSecret(
            resource_id=resource.id,
            host=str(resource.endpoint["host"]),
            port=int(resource.endpoint["port"]),
            ciphertext=secret.ciphertext,
            key_id=secret.key_id,
        )

    async def activity(
        self,
        project_id: UUID,
        limit: int,
        *,
        after: tuple[datetime, UUID] | None = None,
        event_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> tuple[ResourceActivity, ...]:
        statement = select(ResourceActivityRow).where(ResourceActivityRow.project_id == project_id)
        if after is not None:
            statement = statement.where(
                tuple_(ResourceActivityRow.created_at, ResourceActivityRow.id) < after
            )
        if event_type is not None:
            statement = statement.where(ResourceActivityRow.action == event_type)
        if since is not None:
            statement = statement.where(ResourceActivityRow.created_at >= since)
        if until is not None:
            statement = statement.where(ResourceActivityRow.created_at <= until)
        rows = await self._session.scalars(
            statement.order_by(
                ResourceActivityRow.created_at.desc(), ResourceActivityRow.id.desc()
            ).limit(limit)
        )
        return tuple(
            ResourceActivity(
                id=row.id,
                actor_id=row.actor_id,
                resource_id=row.resource_id,
                operation_id=row.operation_id,
                action=row.action,
                created_at=row.created_at,
            )
            for row in rows
        )

    async def list_resources(
        self,
        project_id: UUID,
        after: UUID | None,
        limit: int,
        *,
        status: ResourceStatus | None = None,
    ) -> tuple[ResourceDetails, ...]:
        try:
            statement = select(Resource).where(Resource.project_id == project_id)
            if after is not None:
                statement = statement.where(Resource.id > after)
            if status is not None:
                statement = statement.where(Resource.status == status)
            rows = await self._session.scalars(statement.order_by(Resource.id).limit(limit))
            return tuple(self._resource_details(row) for row in rows)
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def find_resource(self, project_id: UUID, resource_id: UUID) -> ResourceDetails | None:
        try:
            row = await self._session.scalar(
                select(Resource).where(
                    Resource.id == resource_id, Resource.project_id == project_id
                )
            )
            return None if row is None else self._resource_details(row)
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def find_operation(self, project_id: UUID, operation_id: UUID) -> OperationDetails | None:
        try:
            row = await self._session.execute(
                select(Operation, Resource)
                .join(Resource, Resource.id == Operation.resource_id)
                .where(Operation.id == operation_id, Resource.project_id == project_id)
            )
            found = row.first()
            if found is None:
                return None
            operation, _resource = found
            return OperationDetails(
                operation.id,
                operation.resource_id,
                operation.action,
                operation.status,
                operation.attempts,
                operation.next_attempt_at,
                operation.error_code,
            )
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    @staticmethod
    def _resource_details(row: Resource) -> ResourceDetails:
        return ResourceDetails(
            row.id,
            row.project_id,
            row.environment_id,
            row.owner_id,
            row.display_name,
            row.template_id,
            row.target_id,
            row.size_id,
            row.desired_state,
            row.status,
            row.revision,
            row.created_at,
            row.expires_at,
            row.failure_code,
        )

    async def accept_database_request(
        self,
        *,
        project_id: UUID,
        actor_id: UUID,
        lifecycle: ResourceLifecycle,
        admission: ResourceAdmission,
        key: IdempotencyKey,
        request_hash: str,
    ) -> AcceptedResourceRequest:
        try:
            requested_resource = lifecycle.resource
            if project_id != requested_resource.project_id:
                raise resource_not_found()

            prior = await self._session.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.user_id == actor_id,
                    IdempotencyRecord.project_id == requested_resource.project_id,
                    IdempotencyRecord.route == "/api/v1/resources",
                    IdempotencyRecord.key == key.value,
                )
            )
            if prior is not None:
                if prior.request_hash != request_hash:
                    raise PlatformRequestError(
                        "idempotency_conflict",
                        "Idempotency key was already used for a different request",
                        409,
                    )
                operation = await self._session.get(Operation, prior.operation_id)
                if operation is None:
                    raise resource_not_found()
                return AcceptedResourceRequest(
                    prior.resource_id,
                    prior.operation_id,
                    cast(OperationStatus, operation.status),
                )

            if (
                admission.project_id != project_id
                or admission.environment_id != requested_resource.environment_id
                or admission.target_id != requested_resource.specification.target_id
            ):
                raise resource_not_found()
            state = requested_resource
            now = state.created_at
            resource_id, operation_id = state.id, uuid4()
            resource = Resource(
                id=resource_id,
                environment_id=state.environment_id,
                owner_id=state.owner_id,
                project_id=state.project_id,
                display_name=state.name.value,
                template_id=state.specification.template_id,
                target_id=state.specification.target_id,
                size_id=state.specification.size_id,
                configuration={
                    "version": state.specification.version,
                    "max_lifetime_seconds": state.specification.max_lifetime_seconds,
                    "cpu_millis": state.specification.cpu_millis,
                    "memory_bytes": state.specification.memory_bytes,
                    "storage_bytes": state.specification.storage_bytes,
                    "storage_enforcement": state.specification.storage_enforcement,
                },
                desired_state=state.desired_state.value,
                status=state.status.value,
                revision=state.revision,
                generation=state.generation,
                installation_id=state.installation_id,
                created_at=now,
                expires_at=state.lease.expires_at,
            )
            operation = Operation(
                id=operation_id,
                resource_id=resource_id,
                resource_revision=1,
                action="provision",
                status="pending",
                attempts=0,
                next_attempt_at=now,
                deadline_at=now + timedelta(minutes=5),
                provider_outcome_uncertain=False,
                created_at=now,
            )
            # Explicit parent flushes keep insertion order independent of ORM
            # relationship declarations while retaining one atomic transaction.
            self._session.add(resource)
            await self._session.flush()
            self._session.add(operation)
            await self._session.flush()
            await enqueue_resource_operation(self._session, operation.id, now)
            self._session.add_all(
                [
                    Reservation(
                        resource_id=resource_id,
                        cpu_millis=state.specification.cpu_millis,
                        memory_bytes=state.specification.memory_bytes,
                        storage_bytes=state.specification.storage_bytes,
                    ),
                    IdempotencyRecord(
                        user_id=actor_id,
                        project_id=state.project_id,
                        route="/api/v1/resources",
                        key=key.value,
                        request_hash=request_hash,
                        resource_id=resource_id,
                        operation_id=operation_id,
                        created_at=now,
                    ),
                    ResourceActivityRow(
                        actor_id=actor_id,
                        project_id=state.project_id,
                        resource_id=resource_id,
                        operation_id=operation_id,
                        action="resource_requested",
                        created_at=now,
                    ),
                ]
            )
            await self._session.flush()
            return AcceptedResourceRequest(resource_id, operation_id, "pending")
        except PlatformRequestError:
            raise
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc

    async def lock_admission(
        self,
        *,
        project_id: UUID,
        actor_id: UUID,
        lifecycle: ResourceLifecycle,
        key: IdempotencyKey,
        request_hash: str,
    ) -> ResourceAdmission | AcceptedResourceRequest:
        """Lock quota facts so the handler can apply the domain admission rule."""
        try:
            resource = lifecycle.resource
            if project_id != resource.project_id:
                raise resource_not_found()
            registration = await self._session.scalar(
                select(ProjectRow).where(ProjectRow.id == project_id).with_for_update(read=True)
            )
            if registration is None or not registration.configured:
                raise resource_not_found()
            environment = await self._session.scalar(
                select(ProjectEnvironmentRow).where(
                    ProjectEnvironmentRow.id == resource.environment_id,
                    ProjectEnvironmentRow.project_id == project_id,
                )
            )
            if environment is None:
                raise resource_not_found()
            if resource.environment_id is None:
                raise resource_not_found()

            quota_keys = sorted(
                (("project", str(project_id)), ("target", resource.specification.target_id))
            )
            budgets: dict[tuple[str, str], QuotaBudget] = {}
            for scope, scope_id in quota_keys:
                budget = await self._session.scalar(
                    select(QuotaBudget)
                    .where(QuotaBudget.scope == scope, QuotaBudget.scope_id == scope_id)
                    .with_for_update()
                )
                if budget is None:
                    raise PlatformRequestError(
                        "quota_unconfigured", "Required resource quota is not configured", 503
                    )
                budgets[(scope, scope_id)] = budget

            # A request sharing this project quota can wait behind a committed request.
            # Recheck idempotency after the lock and before applying the capacity rule.
            prior = await self._session.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.user_id == actor_id,
                    IdempotencyRecord.project_id == project_id,
                    IdempotencyRecord.route == "/api/v1/resources",
                    IdempotencyRecord.key == key.value,
                )
            )
            if prior is not None:
                if prior.request_hash != request_hash:
                    raise PlatformRequestError(
                        "idempotency_conflict",
                        "Idempotency key was already used for a different request",
                        409,
                    )
                operation = await self._session.get(Operation, prior.operation_id)
                if operation is None:
                    raise resource_not_found()
                return AcceptedResourceRequest(
                    prior.resource_id,
                    prior.operation_id,
                    cast(OperationStatus, operation.status),
                )

            async def usage_for(scope: str, scope_id: str) -> Capacity:
                filters = (
                    (Resource.project_id == project_id,)
                    if scope == "project"
                    else (Resource.target_id == resource.specification.target_id,)
                )
                totals = (
                    await self._session.execute(
                        select(
                            func.count(Resource.id),
                            func.coalesce(func.sum(Reservation.cpu_millis), 0),
                            func.coalesce(func.sum(Reservation.memory_bytes), 0),
                            func.coalesce(func.sum(Reservation.storage_bytes), 0),
                        )
                        .select_from(Reservation)
                        .join(Resource, Resource.id == Reservation.resource_id)
                        .where(Reservation.released_at.is_(None), *filters)
                    )
                ).one()
                return Capacity(totals[0], totals[1], totals[2], totals[3])

            project_budget = budgets[("project", str(project_id))]
            target_budget = budgets[("target", resource.specification.target_id)]
            project_usage = await usage_for("project", str(project_id))
            target_usage = await usage_for("target", resource.specification.target_id)
            accepted_at = await self._session.scalar(select(func.clock_timestamp()))
            if not isinstance(accepted_at, datetime) or accepted_at.tzinfo is None:
                raise ledger_unavailable()
            return ResourceAdmission(
                project_id=project_id,
                environment_id=resource.environment_id,
                target_id=resource.specification.target_id,
                project_usage=project_usage,
                project_limit=Capacity(
                    project_budget.max_resources,
                    project_budget.max_cpu_millis,
                    project_budget.max_memory_bytes,
                    project_budget.max_storage_bytes,
                ),
                target_usage=target_usage,
                target_limit=Capacity(
                    target_budget.max_resources,
                    target_budget.max_cpu_millis,
                    target_budget.max_memory_bytes,
                    target_budget.max_storage_bytes,
                ),
                accepted_at=accepted_at.astimezone(UTC),
            )
        except PlatformRequestError:
            raise
        except SQLAlchemyError as exc:
            raise ledger_unavailable() from exc
