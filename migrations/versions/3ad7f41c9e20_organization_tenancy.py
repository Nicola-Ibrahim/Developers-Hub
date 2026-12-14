"""Introduce customer organizations and tenant-scoped project ownership.

Revision ID: 3ad7f41c9e20
Revises: e4b85c2a9170
"""

from collections.abc import Sequence
from uuid import UUID

import sqlalchemy as sa
from alembic import context, op

revision: str = "3ad7f41c9e20"
down_revision: str | Sequence[str] | None = "e4b85c2a9170"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _legacy_organization() -> tuple[UUID, str, UUID]:
    values = context.config.attributes.get("legacy_organization") or {}
    try:
        name = values["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise ValueError("Invalid organization name")
        return (
            UUID(str(values["id"])),
            name.strip(),
            UUID(str(values["owner_user_id"])),
        )
    except (KeyError, ValueError, TypeError) as error:
        raise RuntimeError(
            "Existing projects require LEGACY_ORGANIZATION_ID, "
            "LEGACY_ORGANIZATION_NAME, and LEGACY_ORGANIZATION_OWNER_USER_ID "
            "to migrate safely."
        ) from error


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_organizations"),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'member')",
            name="ck_organization_memberships_role",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("organization_id", "user_id", name="pk_organization_memberships"),
    )
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("invited_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('admin', 'member')", name="ck_organization_invitations_role"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id", name="pk_organization_invitations"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_invitation_user"),
    )
    op.create_table(
        "beta_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_beta_invitations"),
        sa.UniqueConstraint("token_digest", name="uq_beta_invitations_token_digest"),
    )
    op.create_index(
        "uq_beta_invitation_pending_username",
        "beta_invitations",
        ["username"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL"),
    )
    op.create_index("ix_beta_invitations_username", "beta_invitations", ["username"])

    customer_data_count = op.get_bind().scalar(
        sa.text("SELECT (SELECT count(*) FROM projects) + (SELECT count(*) FROM teams)")
    )
    if customer_data_count:
        organization_id, name, owner_id = _legacy_organization()
        owner_exists = op.get_bind().scalar(
            sa.text("SELECT EXISTS (SELECT 1 FROM users WHERE id = :id AND is_active = true)"),
            {"id": owner_id},
        )
        if not owner_exists:
            raise RuntimeError("Configured legacy organization owner must be an active user.")
        op.execute(
            sa.text(
                "INSERT INTO organizations (id, name, created_at, active) "
                "VALUES (:id, :name, CURRENT_TIMESTAMP, true)"
            ).bindparams(id=organization_id, name=name)
        )
        op.execute(
            sa.text(
                "INSERT INTO organization_memberships "
                "(organization_id, user_id, role, joined_at, active) "
                "VALUES (:organization_id, :owner_id, 'owner', CURRENT_TIMESTAMP, true)"
            ).bindparams(organization_id=organization_id, owner_id=owner_id)
        )
        op.add_column("teams", sa.Column("organization_id", sa.Uuid(), nullable=True))
        op.add_column("projects", sa.Column("organization_id", sa.Uuid(), nullable=True))
        op.execute(sa.text("UPDATE teams SET organization_id = :id").bindparams(id=organization_id))
        op.execute(
            sa.text("UPDATE projects SET organization_id = :id").bindparams(id=organization_id)
        )
        op.execute(
            sa.text(
                "INSERT INTO organization_memberships "
                "(organization_id, user_id, role, joined_at, active) "
                "SELECT DISTINCT :organization_id, user_id, 'member', CURRENT_TIMESTAMP, true "
                "FROM memberships ON CONFLICT (organization_id, user_id) DO NOTHING"
            ).bindparams(organization_id=organization_id)
        )
    else:
        op.add_column("teams", sa.Column("organization_id", sa.Uuid(), nullable=True))
        op.add_column("projects", sa.Column("organization_id", sa.Uuid(), nullable=True))

    op.alter_column("teams", "organization_id", nullable=False)
    op.alter_column("projects", "organization_id", nullable=False)
    op.drop_constraint("uq_teams_name", "teams", type_="unique")
    op.create_unique_constraint("uq_team_organization_name", "teams", ["organization_id", "name"])
    op.create_unique_constraint("uq_team_organization_id", "teams", ["organization_id", "id"])
    op.create_foreign_key(
        "fk_teams_organization_id_organizations",
        "teams",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("fk_projects_owning_team_id_teams", "projects", type_="foreignkey")
    op.drop_constraint("uq_projects_name", "projects", type_="unique")
    op.create_unique_constraint(
        "uq_project_organization_name", "projects", ["organization_id", "name"]
    )
    op.create_unique_constraint("uq_project_organization_id", "projects", ["organization_id", "id"])
    op.create_foreign_key(
        "fk_projects_organization_id_organizations",
        "projects",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_project_owning_team_organization",
        "projects",
        "teams",
        ["organization_id", "owning_team_id"],
        ["organization_id", "id"],
    )

    op.add_column("memberships", sa.Column("organization_id", sa.Uuid(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE memberships AS m SET organization_id = p.organization_id "
            "FROM projects AS p WHERE p.id = m.project_id"
        )
    )
    op.alter_column("memberships", "organization_id", nullable=False)
    op.drop_constraint("fk_memberships_project_id_projects", "memberships", type_="foreignkey")
    op.create_foreign_key(
        "fk_memberships_organization_id_organizations",
        "memberships",
        "organizations",
        ["organization_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_membership_project_organization",
        "memberships",
        "projects",
        ["organization_id", "project_id"],
        ["organization_id", "id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_membership_organization_member",
        "memberships",
        "organization_memberships",
        ["organization_id", "user_id"],
        ["organization_id", "user_id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    raise RuntimeError(
        "Customer ownership migration is intentionally irreversible after tenant data."
    )
