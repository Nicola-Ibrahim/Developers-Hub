"""Scope repository access to its project and active membership.

Revision ID: e4b85c2a9170
Revises: f2a9c071d843
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4b85c2a9170"
down_revision: str | Sequence[str] | None = "f2a9c071d843"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("repository_accesses", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.execute(
        """
        UPDATE repository_accesses AS assignment
        SET project_id = repository.project_id
        FROM connected_repositories AS repository
        WHERE repository.id = assignment.repository_id
        """
    )
    # Remove stale grants that do not represent a current project membership.
    op.execute(
        """
        DELETE FROM repository_accesses AS assignment
        WHERE NOT EXISTS (
            SELECT 1
            FROM memberships AS membership
            WHERE membership.project_id = assignment.project_id
              AND membership.user_id = assignment.user_id
        )
        """
    )
    op.alter_column("repository_accesses", "project_id", nullable=False)
    op.create_unique_constraint(
        "uq_memberships_project_user", "memberships", ["project_id", "user_id"]
    )
    op.drop_constraint(
        op.f("fk_repository_accesses_repository_id_connected_repositories"),
        "repository_accesses",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_repository_accesses_user_id_users"),
        "repository_accesses",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_repository_access_repository_project",
        "repository_accesses",
        "connected_repositories",
        ["project_id", "repository_id"],
        ["project_id", "id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_repository_access_membership_project",
        "repository_accesses",
        "memberships",
        ["project_id", "user_id"],
        ["project_id", "user_id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_repository_access_membership_project", "repository_accesses", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_repository_access_repository_project", "repository_accesses", type_="foreignkey"
    )
    op.create_foreign_key(
        op.f("fk_repository_accesses_repository_id_connected_repositories"),
        "repository_accesses",
        "connected_repositories",
        ["repository_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_repository_accesses_user_id_users"),
        "repository_accesses",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("uq_memberships_project_user", "memberships", type_="unique")
    op.drop_column("repository_accesses", "project_id")
