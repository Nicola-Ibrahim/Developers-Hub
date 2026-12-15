"""Store the verified GitHub user who authorized each installation."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ce82a1d7395b"
down_revision: str | Sequence[str] | None = "ab41d9e05c22"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_connectors", sa.Column("github_user_id", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "platform_connectors", sa.Column("github_user_login", sa.String(255), nullable=True)
    )
    op.create_check_constraint(
        "ck_platform_connectors_github_user_identity",
        "platform_connectors",
        "(github_user_id IS NULL AND github_user_login IS NULL) OR "
        "(github_user_id > 0 AND length(trim(github_user_login)) > 0)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_platform_connectors_github_user_identity", "platform_connectors", type_="check"
    )
    op.drop_column("platform_connectors", "github_user_login")
    op.drop_column("platform_connectors", "github_user_id")
