"""Persist immutable build context paths.

Revision ID: af21b7c9d630
Revises: 8b104f3d9c62
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "af21b7c9d630"
down_revision: str | Sequence[str] | None = "8b104f3d9c62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "builds",
        sa.Column(
            "dockerfile_path",
            sa.String(length=255),
            server_default="Dockerfile",
            nullable=False,
        ),
    )
    op.add_column(
        "builds",
        sa.Column("build_context", sa.String(length=255), server_default=".", nullable=False),
    )
    op.create_check_constraint(
        "dockerfile_path",
        "builds",
        "dockerfile_path !~ '(^/|/$|//|(^|/)\\.\\.(/|$)|(^|/)\\.(/|$))' "
        "AND position(chr(92) in dockerfile_path) = 0 "
        "AND length(dockerfile_path) BETWEEN 1 AND 255",
    )
    op.create_check_constraint(
        "build_context",
        "builds",
        "build_context = '.' OR (build_context !~ '(^/|/$|//|(^|/)\\.\\.(/|$)|(^|/)\\.(/|$))' "
        "AND position(chr(92) in build_context) = 0 "
        "AND length(build_context) BETWEEN 1 AND 255 "
        "AND dockerfile_path LIKE build_context || '/%')",
    )
    op.alter_column("builds", "dockerfile_path", server_default=None)
    op.alter_column("builds", "build_context", server_default=None)
    op.create_index(
        "ix_builds_status_claim_expiry_created",
        "builds",
        ["status", "claim_expires_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_builds_status_claim_expiry_created", table_name="builds")
    op.drop_constraint("ck_builds_build_context", "builds", type_="check")
    op.drop_constraint("ck_builds_dockerfile_path", "builds", type_="check")
    op.drop_column("builds", "build_context")
    op.drop_column("builds", "dockerfile_path")
