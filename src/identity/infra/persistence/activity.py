"""Shared insertion for Identity security-history activity records."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from identity.infra.persistence.models.activity import IdentityActivityRow


def record_identity_activity(
    session: AsyncSession,
    actor_id: UUID | None,
    subject_id: UUID | None,
    project_id: UUID | None,
    action: str,
    outcome: str,
    created_at: datetime,
) -> None:
    """Add an audit row to the caller's transaction without flushing or committing."""
    session.add(
        IdentityActivityRow(
            actor_id=actor_id,
            subject_id=subject_id,
            project_id=project_id,
            action=action,
            outcome=outcome,
            created_at=created_at,
        )
    )
