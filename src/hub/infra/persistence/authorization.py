"""Load locked ownership facts for policy evaluation inside the ACTION transaction."""

from dataclasses import replace
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hub.infra.persistence.models.integrations import (
    ConnectedRepositoryRow,
    ConnectorRow,
    RepositoryAccessRow,
)
from hub.infra.persistence.models.resources import Operation, Resource
from shared.authorization.models import AuthorizationRequest


async def target_project_id(session: AsyncSession, command_or_query: object) -> UUID | None:
    """Resolve the target's project inside the action transaction."""
    operation_id = getattr(command_or_query, "operation_id", None)
    if isinstance(operation_id, UUID):
        return cast(
            UUID | None,
            await session.scalar(
                select(Resource.project_id)
                .join(Operation, Resource.id == Operation.resource_id)
                .where(Operation.id == operation_id)
            ),
        )
    resource_id = getattr(command_or_query, "resource_id", None)
    if isinstance(resource_id, UUID):
        return cast(
            UUID | None,
            await session.scalar(select(Resource.project_id).where(Resource.id == resource_id)),
        )
    repository_id = getattr(command_or_query, "repository_id", None)
    if isinstance(repository_id, UUID):
        return cast(
            UUID | None,
            await session.scalar(
                select(ConnectedRepositoryRow.project_id).where(
                    ConnectedRepositoryRow.id == repository_id
                )
            ),
        )
    connector_id = getattr(command_or_query, "connector_id", None)
    if isinstance(connector_id, UUID):
        return cast(
            UUID | None,
            await session.scalar(
                select(ConnectorRow.project_id).where(ConnectorRow.id == connector_id)
            ),
        )
    return None


async def trusted_ownership_facts(
    session: AsyncSession,
    command_or_query: object,
    project_id: UUID,
    facts: AuthorizationRequest,
) -> AuthorizationRequest:
    """Read existence and owner facts using only the caller's locked project target."""
    operation_id = getattr(command_or_query, "operation_id", None)
    if isinstance(operation_id, UUID):
        result = await session.execute(
            select(Operation.id, Resource.owner_id)
            .join(Resource, Resource.id == Operation.resource_id)
            .where(
                Operation.id == operation_id,
                Resource.project_id == project_id,
            )
            .with_for_update(of=Resource)
        )
        operation = result.first()
        return replace(
            facts,
            owner_id=operation.owner_id if operation is not None else None,
            target_exists=operation is not None,
        )

    resource_id = getattr(command_or_query, "resource_id", None)
    if isinstance(resource_id, UUID):
        row = await session.scalar(
            select(Resource)
            .where(
                Resource.id == resource_id,
                Resource.project_id == project_id,
            )
            .with_for_update()
        )
        return replace(
            facts,
            owner_id=row.owner_id if row is not None else None,
            target_exists=row is not None,
        )
    return facts


async def repository_role_for_operation(
    session: AsyncSession,
    *,
    project_id: UUID,
    repository_id: UUID,
    user_id: UUID,
) -> tuple[bool, str | None]:
    """Resolve repository permissions while locking the project-scoped repository target."""
    result = await session.execute(
        select(ConnectedRepositoryRow.id, RepositoryAccessRow.role)
        .select_from(ConnectedRepositoryRow)
        .outerjoin(
            RepositoryAccessRow,
            (RepositoryAccessRow.repository_id == ConnectedRepositoryRow.id)
            & (RepositoryAccessRow.user_id == user_id),
        )
        .where(
            ConnectedRepositoryRow.id == repository_id,
            ConnectedRepositoryRow.project_id == project_id,
        )
        .with_for_update(read=True, of=ConnectedRepositoryRow)
    )
    row = result.first()
    return (False, None) if row is None else (True, row.role)
