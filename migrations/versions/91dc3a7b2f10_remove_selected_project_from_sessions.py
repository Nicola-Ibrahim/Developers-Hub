"""remove project selection from browser sessions

Revision ID: 91dc3a7b2f10
Revises: 2a9c6e14b7d3
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "91dc3a7b2f10"
down_revision: str | Sequence[str] | None = "2a9c6e14b7d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("fk_browser_sessions_selected_project_id_projects"),
        "browser_sessions",
        type_="foreignkey",
    )
    op.drop_column("browser_sessions", "selected_project_id")


def downgrade() -> None:
    import sqlalchemy as sa

    op.add_column(
        "browser_sessions", sa.Column("selected_project_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        op.f("fk_browser_sessions_selected_project_id_projects"),
        "browser_sessions",
        "projects",
        ["selected_project_id"],
        ["id"],
    )
