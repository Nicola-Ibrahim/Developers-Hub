"""Transactional outbox publisher for durable resource operations."""

from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.delivery import BuildTaskScheduler, DeploymentTaskScheduler
from hub.application.interfaces.environments import PullRequestPreviewCleanupScheduler
from hub.application.interfaces.resources import ResourceOperationScheduler
from hub.application.shared.errors import ledger_unavailable
from hub.infra.task_topics import (
    BUILD_EXECUTION,
    DEPLOYMENT_EXECUTION,
    PREVIEW_DEPLOYMENT,
    PULL_REQUEST_PREVIEW_CLEANUP,
    RESOURCE_OPERATION,
)
from shared.outbox.repository import OutboxRepository


async def enqueue_resource_operation(
    session: AsyncSession, operation_id: UUID, available_at: datetime
) -> None:
    await OutboxRepository().enqueue(
        session,
        RESOURCE_OPERATION,
        {"operation_id": str(operation_id)},
        available_at=available_at,
    )


async def enqueue_build_execution(
    session: AsyncSession, build_id: UUID, generation: int, available_at: datetime
) -> None:
    await OutboxRepository().enqueue(
        session,
        BUILD_EXECUTION,
        {"build_id": str(build_id), "generation": generation},
        message_id=uuid5(NAMESPACE_URL, f"developers-hub:build:{build_id}:{generation}"),
        available_at=available_at,
    )


async def enqueue_deployment_execution(
    session: AsyncSession, deployment_id: UUID, generation: int, available_at: datetime
) -> None:
    await OutboxRepository().enqueue(
        session,
        DEPLOYMENT_EXECUTION,
        {"deployment_id": str(deployment_id), "generation": generation},
        message_id=uuid5(NAMESPACE_URL, f"developers-hub:deployment:{deployment_id}:{generation}"),
        available_at=available_at,
    )


def preview_deployment_message_id(environment_id: UUID, build_id: UUID) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        f"developers-hub:preview-deployment:{environment_id}:{build_id}",
    )


async def enqueue_preview_deployment(
    session: AsyncSession,
    *,
    project_id: UUID,
    environment_id: UUID,
    build_id: UUID,
    available_at: datetime,
) -> None:
    await OutboxRepository().enqueue(
        session,
        PREVIEW_DEPLOYMENT,
        {
            "project_id": str(project_id),
            "environment_id": str(environment_id),
            "build_id": str(build_id),
        },
        message_id=preview_deployment_message_id(environment_id, build_id),
        available_at=available_at,
    )


async def enqueue_pull_request_preview_cleanup(
    session: AsyncSession,
    *,
    provider_repository_id: str,
    pull_request_number: int,
    delivery_id: UUID,
) -> None:
    await OutboxRepository().enqueue(
        session,
        PULL_REQUEST_PREVIEW_CLEANUP,
        {
            "provider_repository_id": provider_repository_id,
            "pull_request_number": pull_request_number,
        },
        message_id=delivery_id,
    )


class SqlAlchemyResourceOperationScheduler(ResourceOperationScheduler):
    """Schedule work in the action's shared SQLAlchemy transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def schedule(self, operation_id: UUID, *, available_at: datetime) -> None:
        try:
            await enqueue_resource_operation(self._session, operation_id, available_at)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error


class SqlAlchemyBuildTaskScheduler(BuildTaskScheduler):
    """Schedule an immutable build generation in the caller's ACTION transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def schedule(self, build_id: UUID, generation: int, *, available_at: datetime) -> None:
        try:
            await enqueue_build_execution(self._session, build_id, generation, available_at)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error


class SqlAlchemyDeploymentTaskScheduler(DeploymentTaskScheduler):
    """Schedule an immutable deployment generation in the caller's ACTION transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def schedule(
        self, deployment_id: UUID, generation: int, *, available_at: datetime
    ) -> None:
        try:
            await enqueue_deployment_execution(
                self._session, deployment_id, generation, available_at
            )
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error


class SqlAlchemyPullRequestPreviewCleanupScheduler(PullRequestPreviewCleanupScheduler):
    """Write verified GitHub delivery cleanup intent into the action's outbox."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def schedule(
        self,
        *,
        provider_repository_id: str,
        pull_request_number: int,
        delivery_id: UUID,
    ) -> UUID:
        try:
            await enqueue_pull_request_preview_cleanup(
                self._session,
                provider_repository_id=provider_repository_id,
                pull_request_number=pull_request_number,
                delivery_id=delivery_id,
            )
            return delivery_id
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error
