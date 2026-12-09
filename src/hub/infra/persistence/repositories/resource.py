"""Aggregate persistence for resource requests and lifecycle transitions."""

from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.resources import (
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
    ResourceSecret,
)
from hub.infra.persistence.outbox import enqueue_resource_operation
from hub.infra.persistence.resource_mapping import (
    apply_resource_lifecycle,
    apply_resource_operation,
    operation_row_from_state,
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
        self._locked_resources: dict[UUID, Resource] = {}
        self._locked_operations: dict[UUID, Operation] = {}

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
        self._locked_resources[resource.id] = resource
        return resource_lifecycle_from_row(resource)

    async def current_time(self) -> datetime:
        now = await self._session.scalar(select(func.clock_timestamp()))
        assert isinstance(now, datetime)

        return now.astimezone(UTC)

    async def save_renewal(self, lifecycle: ResourceLifecycle) -> ResourceSnapshot:
        resource = self._locked_resources.get(lifecycle.resource.id)
        if resource is None or resource.project_id != lifecycle.resource.project_id:
            raise resource_not_found()
        apply_resource_lifecycle(resource, lifecycle)
        return _snapshot(resource)

    async def load_deletion_operation(
        self, *, resource_id: UUID, resource_generation: int
    ) -> ResourceOperation | None:
        row = await self._session.scalar(
            select(Operation)
            .where(
                Operation.resource_id == resource_id,
                Operation.resource_revision == resource_generation,
                Operation.action == "delete",
            )
            .with_for_update()
        )
        if row is None:
            return None
        self._locked_operations[row.id] = row
        return resource_operation_from_row(row)

    async def save_deletion(
        self,
        lifecycle: ResourceLifecycle,
        operation_state: ResourceOperation,
        *,
        reason: str,
    ) -> AcceptedResourceRequest:
        resource = self._locked_resources.get(lifecycle.resource.id)
        if resource is None or resource.project_id != lifecycle.resource.project_id:
            raise resource_not_found()
        if (
            operation_state.action != "delete"
            or operation_state.resource_id != lifecycle.resource.id
            or operation_state.resource_revision != lifecycle.resource.generation
        ):
            raise ValueError("Deletion operation does not match the resource lifecycle.")
        apply_resource_lifecycle(resource, lifecycle)
        resource.deletion_reason = reason
        operation = self._locked_operations.get(operation_state.id)
        if operation is None:
            operation = operation_row_from_state(
                operation_state, created_at=operation_state.next_attempt_at
            )
            self._session.add(operation)
        else:
            apply_resource_operation(operation, operation_state)
        await self._session.flush()
        await enqueue_resource_operation(
            self._session, operation_state.id, operation_state.next_attempt_at
        )
        return AcceptedResourceRequest(
            resource.id, operation.id, cast(OperationStatus, operation.status)
        )

    async def connection(self, *, project_id: UUID, resource_id: UUID) -> ResourceConnectionSecret:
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
        return ResourceConnectionSecret(
            resource_id=resource.id,
            host=str(resource.endpoint["host"]),
            port=int(resource.endpoint["port"]),
            ciphertext=secret.ciphertext,
            key_id=secret.key_id,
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
        actor_id: UUID,
        lifecycle: ResourceLifecycle,
        operation: ResourceOperation,
        key: IdempotencyKey,
        request_hash: str,
    ) -> AcceptedResourceRequest:
        try:
            requested_resource = lifecycle.resource
            state = requested_resource
            now = state.created_at
            resource_id = state.id
            if (
                operation.resource_id != resource_id
                or operation.resource_revision != state.generation
                or operation.action != "provision"
            ):
                raise ValueError("Provisioning operation does not match the resource request.")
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
            operation_row = operation_row_from_state(operation, created_at=now)
            # Explicit parent flushes keep insertion order independent of ORM
            # relationship declarations while retaining one atomic transaction.
            self._session.add(resource)
            await self._session.flush()
            self._session.add(operation_row)
            await self._session.flush()
            await enqueue_resource_operation(self._session, operation_row.id, now)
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
                        operation_id=operation.id,
                        created_at=now,
                    ),
                ]
            )
            await self._session.flush()
            return AcceptedResourceRequest(resource_id, operation.id, operation.status)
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
