"""Short-transaction worker claims and recovery for Hub-managed deployments."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.application.interfaces.delivery import (
    DeploymentClaim,
    DeploymentClaimCandidate,
    DeploymentExecutionQueue,
    DeploymentTransitionCandidate,
)
from hub.application.shared.errors import ledger_unavailable
from hub.domain.delivery.deployment import Deployment, DeploymentStatus
from hub.domain.environments.instance import EnvironmentInstance
from hub.infra.persistence.deployment_mapping import (
    deployment_from_row,
    deployment_row_from_state,
)
from hub.infra.persistence.environment_mapping import (
    apply_environment_instance_state,
    environment_instance_from_rows,
)
from hub.infra.persistence.models.deployments import (
    DeploymentExecutionLogRow,
    DeploymentRow,
    EnvironmentInstanceDeploymentRow,
)
from hub.infra.persistence.models.environments import (
    EnvironmentInstanceResourceRow,
    EnvironmentInstanceRow,
)
from hub.infra.persistence.outbox import enqueue_deployment_execution


class SQLAlchemyDeploymentExecutionQueue(DeploymentExecutionQueue):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def claim_candidate(
        self, *, deployment_id: UUID, generation: int
    ) -> DeploymentClaimCandidate | None:
        try:
            async with self._sessions() as session, session.begin():
                now = await self._database_now(session)
                row = await session.scalar(
                    select(DeploymentRow)
                    .where(
                        DeploymentRow.id == deployment_id,
                        DeploymentRow.generation == generation,
                        or_(
                            and_(
                                DeploymentRow.status == DeploymentStatus.REQUESTED.value,
                                DeploymentRow.claim_token.is_(None),
                            ),
                            and_(
                                DeploymentRow.status.in_(
                                    (
                                        DeploymentStatus.DEPLOYING.value,
                                        DeploymentStatus.VERIFYING.value,
                                        DeploymentStatus.DELETING.value,
                                    )
                                ),
                                or_(
                                    DeploymentRow.claim_token.is_(None),
                                    DeploymentRow.claim_expires_at <= now,
                                ),
                            ),
                        ),
                    )
                    .with_for_update(skip_locked=True)
                )
                if row is None:
                    return None
                now = await self._database_now(session)
                deployment = deployment_from_row(row)
                if deployment.claim_expires_at is not None and deployment.claim_expires_at > now:
                    return None
                return DeploymentClaimCandidate(deployment, now)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def persist_claim(
        self, *, expected: DeploymentClaimCandidate, deployment: Deployment
    ) -> DeploymentClaim | None:
        try:
            async with self._sessions() as session, session.begin():
                row = await session.scalar(
                    select(DeploymentRow)
                    .where(
                        DeploymentRow.id == expected.deployment.id,
                        DeploymentRow.project_id == expected.deployment.project_id,
                        DeploymentRow.generation == expected.deployment.generation,
                    )
                    .with_for_update()
                )
                if row is None or deployment_from_row(row) != expected.deployment:
                    return None
                now = await self._database_now(session)
                if (
                    deployment.generation != expected.deployment.generation
                    or deployment.version != expected.deployment.version + 1
                    or deployment.claim_token is None
                    or deployment.claim_expires_at is None
                    or deployment.claim_expires_at <= now
                    or (
                        expected.deployment.claim_expires_at is not None
                        and expected.deployment.claim_expires_at > now
                    )
                    or deployment.status != expected.deployment.status
                    and not (
                        expected.deployment.status is DeploymentStatus.REQUESTED
                        and deployment.status is DeploymentStatus.DEPLOYING
                    )
                ):
                    return None
                self._apply(deployment, row)
                return DeploymentClaim(deployment, deployment.claim_token)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def transition_candidate(
        self, claim: DeploymentClaim
    ) -> DeploymentTransitionCandidate | None:
        try:
            async with self._sessions() as session, session.begin():
                row = await self._locked_claim(session, claim)
                if row is None:
                    return None
                now = await self._database_now(session)
                environment_row = await session.scalar(
                    select(EnvironmentInstanceRow)
                    .where(
                        EnvironmentInstanceRow.project_id == row.project_id,
                        EnvironmentInstanceRow.id == row.environment_id,
                    )
                    .with_for_update()
                )
                if environment_row is None:
                    return None
                environment = await self._environment(session, environment_row)
                return DeploymentTransitionCandidate(deployment_from_row(row), now, environment)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def persist_transition(
        self,
        *,
        claim: DeploymentClaim,
        expected: DeploymentTransitionCandidate,
        deployment: Deployment,
        available_at: datetime | None,
        environment: EnvironmentInstance | None = None,
        log_content: str | None = None,
    ) -> bool:
        try:
            async with self._sessions() as session, session.begin():
                row = await self._locked_claim(session, claim)
                if row is None or deployment_from_row(row) != expected.deployment:
                    return False
                if environment is not None:
                    if expected.environment is None:
                        return False
                    environment_row = await session.scalar(
                        select(EnvironmentInstanceRow)
                        .where(
                            EnvironmentInstanceRow.project_id == expected.environment.project_id,
                            EnvironmentInstanceRow.id == expected.environment.id,
                        )
                        .with_for_update()
                    )
                    if environment_row is None:
                        return False
                    current_environment = await self._environment(session, environment_row)
                    if (
                        current_environment != expected.environment
                        or environment.version != current_environment.version + 1
                        or deployment.id not in environment.deployment_ids
                    ):
                        return False
                if deployment.generation == claim.deployment.generation + 1:
                    if (
                        deployment.status is not DeploymentStatus.REQUESTED
                        or deployment.claim_token is not None
                        or available_at is None
                        or deployment.version != expected.deployment.version + 2
                    ):
                        return False
                elif deployment.generation != claim.deployment.generation:
                    return False
                elif deployment.version != expected.deployment.version + 1:
                    return False
                if log_content is not None and (
                    not isinstance(log_content, str) or len(log_content.encode("utf-8")) > 65_536
                ):
                    return False
                association = None
                if environment is not None:
                    association = await session.scalar(
                        select(EnvironmentInstanceDeploymentRow)
                        .where(
                            EnvironmentInstanceDeploymentRow.project_id == environment.project_id,
                            EnvironmentInstanceDeploymentRow.environment_id == environment.id,
                            EnvironmentInstanceDeploymentRow.deployment_id == deployment.id,
                        )
                        .with_for_update()
                    )
                    if association is None:
                        return False
                self._apply(deployment, row)
                if log_content is not None:
                    log_row = await session.get(
                        DeploymentExecutionLogRow, deployment.id, with_for_update=True
                    )
                    if log_row is None:
                        session.add(
                            DeploymentExecutionLogRow(
                                deployment_id=deployment.id,
                                generation=deployment.generation,
                                content=log_content,
                            )
                        )
                    else:
                        log_row.generation = deployment.generation
                        log_row.content = log_content
                if environment is not None:
                    assert environment_row is not None
                    apply_environment_instance_state(environment, environment_row)
                    assert association is not None
                    association.ready = deployment.id in environment.ready_deployment_ids
                    association.cleanup_pending = (
                        deployment.id in environment.pending_deployment_cleanup_ids
                    )
                if available_at is not None:
                    await enqueue_deployment_execution(
                        session, deployment.id, deployment.generation, available_at
                    )
                return True
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def recoverable_deployments(self, limit: int = 100) -> tuple[tuple[UUID, int], ...]:
        batch_size = min(max(limit, 1), 500)
        try:
            async with self._sessions() as session:
                now = await self._database_now(session)
                rows = await session.execute(
                    select(DeploymentRow.id, DeploymentRow.generation)
                    .where(
                        or_(
                            and_(
                                DeploymentRow.status == DeploymentStatus.REQUESTED.value,
                                DeploymentRow.claim_token.is_(None),
                            ),
                            and_(
                                DeploymentRow.status.in_(
                                    (
                                        DeploymentStatus.DEPLOYING.value,
                                        DeploymentStatus.VERIFYING.value,
                                        DeploymentStatus.DELETING.value,
                                    )
                                ),
                                or_(
                                    DeploymentRow.claim_token.is_(None),
                                    DeploymentRow.claim_expires_at <= now,
                                ),
                            ),
                        )
                    )
                    .order_by(DeploymentRow.created_at, DeploymentRow.id)
                    .limit(batch_size)
                )
                return tuple((deployment_id, int(generation)) for deployment_id, generation in rows)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def _locked_claim(
        self, session: AsyncSession, claim: DeploymentClaim
    ) -> DeploymentRow | None:
        row = await session.scalar(
            select(DeploymentRow)
            .where(
                DeploymentRow.id == claim.deployment.id,
                DeploymentRow.project_id == claim.deployment.project_id,
                DeploymentRow.generation == claim.deployment.generation,
                DeploymentRow.claim_token == claim.claim_token,
            )
            .with_for_update()
        )
        if row is None:
            return None
        now = await self._database_now(session)
        if row.claim_expires_at is None or row.claim_expires_at <= now:
            return None
        return row

    async def _environment(
        self, session: AsyncSession, row: EnvironmentInstanceRow
    ) -> EnvironmentInstance:
        resources = tuple(
            await session.scalars(
                select(EnvironmentInstanceResourceRow).where(
                    EnvironmentInstanceResourceRow.project_id == row.project_id,
                    EnvironmentInstanceResourceRow.environment_id == row.id,
                )
            )
        )
        deployments = tuple(
            await session.scalars(
                select(EnvironmentInstanceDeploymentRow).where(
                    EnvironmentInstanceDeploymentRow.project_id == row.project_id,
                    EnvironmentInstanceDeploymentRow.environment_id == row.id,
                )
            )
        )
        return environment_instance_from_rows(row, resources, deployments)

    @staticmethod
    def _apply(deployment: Deployment, row: DeploymentRow) -> None:
        updated = deployment_row_from_state(deployment)
        for field in (
            "status",
            "build_id",
            "build_ready",
            "generation",
            "version",
            "attempts",
            "started_at",
            "endpoint_observed_at",
            "ready_at",
            "completed_at",
            "deletion_requested_at",
            "deleted_at",
            "provider_reference",
            "claim_token",
            "claim_expires_at",
            "endpoint_url",
            "routing_reference",
            "failure_code",
        ):
            setattr(row, field, getattr(updated, field))

    @staticmethod
    async def _database_now(session: AsyncSession) -> datetime:
        value = await session.scalar(select(func.now()))
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise RuntimeError("Database clock returned an invalid timestamp")
        return value.astimezone(UTC)
