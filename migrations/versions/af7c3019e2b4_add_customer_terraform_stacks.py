"""Persist approved customer-owned Terraform stacks and runs."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "af7c3019e2b4"
down_revision: str | Sequence[str] | None = "2c9e8a4d1f70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customer_aws_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("role_arn", sa.String(length=640), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.Column("region", sa.String(length=40), nullable=False),
        sa.Column("state_bucket", sa.String(length=63), nullable=False),
        sa.Column("state_key_prefix", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_account_id", sa.String(length=12), nullable=True),
        sa.CheckConstraint(
            "status IN ('unverified', 'verified', 'disconnected')",
            name=op.f("ck_customer_aws_connections_status_valid"),
        ),
        sa.CheckConstraint(
            "version >= 0", name=op.f("ck_customer_aws_connections_version_nonnegative")
        ),
        sa.CheckConstraint(
            "(status = 'verified' AND verified_at IS NOT NULL "
            "AND verified_account_id IS NOT NULL) OR "
            "(status IN ('unverified', 'disconnected') AND verified_at IS NULL "
            "AND verified_account_id IS NULL)",
            name=op.f("ck_customer_aws_connections_verification_state"),
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_aws_connections")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_customer_aws_connection_org_id")
        ),
    )
    op.create_index(
        "ix_customer_aws_connections_organization_id",
        "customer_aws_connections",
        ["organization_id"],
    )

    op.create_table(
        "terraform_stacks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("blueprint", sa.String(length=100), nullable=False),
        sa.Column("blueprint_version", sa.String(length=20), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active_run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('ready', 'applying', 'failed', 'disconnected')",
            name=op.f("ck_terraform_stacks_status_valid"),
        ),
        sa.CheckConstraint("revision >= 1", name=op.f("ck_terraform_stacks_revision_positive")),
        sa.CheckConstraint("version >= 1", name=op.f("ck_terraform_stacks_version_positive")),
        sa.CheckConstraint(
            "blueprint = 'aws-fastapi-vps-postgresql' AND blueprint_version = '1.0.0'",
            name=op.f("ck_terraform_stacks_blueprint_supported"),
        ),
        sa.CheckConstraint(
            "(status = 'applying' AND active_run_id IS NOT NULL) OR "
            "(status <> 'applying' AND active_run_id IS NULL)",
            name=op.f("ck_terraform_stacks_active_run_state"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "connection_id"],
            ["customer_aws_connections.organization_id", "customer_aws_connections.id"],
            name=op.f("fk_terraform_stack_customer_connection"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_terraform_stacks")),
        sa.UniqueConstraint("organization_id", "name", name=op.f("uq_terraform_stack_name")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_terraform_stack_org_id")),
    )
    op.create_index("ix_terraform_stacks_organization_id", "terraform_stacks", ["organization_id"])

    op.create_table(
        "terraform_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("stack_id", sa.Uuid(), nullable=False),
        sa.Column("stack_revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("dispatch_generation", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("plan_digest", sa.String(length=64), nullable=True),
        sa.Column("plan_storage_key", sa.String(length=1000), nullable=True),
        sa.Column("plan_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outputs", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'planned', 'approved', 'applying', "
            "'succeeded', 'failed', 'stale')",
            name=op.f("ck_terraform_runs_status_valid"),
        ),
        sa.CheckConstraint(
            "stack_revision >= 1", name=op.f("ck_terraform_runs_stack_revision_positive")
        ),
        sa.CheckConstraint(
            "attempts BETWEEN 0 AND 5", name=op.f("ck_terraform_runs_attempts_range")
        ),
        sa.CheckConstraint(
            "dispatch_generation >= 0",
            name=op.f("ck_terraform_runs_dispatch_generation_nonnegative"),
        ),
        sa.CheckConstraint(
            "(status IN ('running', 'applying') AND claim_token IS NOT NULL "
            "AND claim_expires_at IS NOT NULL) OR "
            "(status NOT IN ('running', 'applying') AND claim_token IS NULL "
            "AND claim_expires_at IS NULL)",
            name=op.f("ck_terraform_runs_claim_state"),
        ),
        sa.CheckConstraint(
            "(status IN ('succeeded', 'failed', 'stale') "
            "AND completed_at IS NOT NULL) OR "
            "(status NOT IN ('succeeded', 'failed', 'stale') "
            "AND completed_at IS NULL)",
            name=op.f("ck_terraform_runs_completion_state"),
        ),
        sa.CheckConstraint(
            "(plan_digest IS NULL AND plan_storage_key IS NULL) OR "
            "(plan_digest ~ '^[a-f0-9]{64}$' AND plan_storage_key IS NOT NULL)",
            name=op.f("ck_terraform_runs_plan_artifact_state"),
        ),
        sa.CheckConstraint(
            "(status NOT IN ('planned', 'approved') OR "
            "(plan_digest IS NOT NULL AND plan_summary IS NOT NULL))",
            name=op.f("ck_terraform_runs_planned_artifact_state"),
        ),
        sa.CheckConstraint(
            "(approved_by IS NULL AND approved_at IS NULL) OR "
            "(approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name=op.f("ck_terraform_runs_approval_state"),
        ),
        sa.CheckConstraint(
            "(status NOT IN ('applying', 'succeeded') OR "
            "(plan_digest IS NOT NULL AND approved_by IS NOT NULL))",
            name=op.f("ck_terraform_runs_approved_plan_required"),
        ),
        sa.CheckConstraint(
            "(status = 'failed' AND error_code IS NOT NULL) OR "
            "(status <> 'failed' AND error_code IS NULL)",
            name=op.f("ck_terraform_runs_error_state"),
        ),
        sa.CheckConstraint(
            "(status = 'succeeded' AND outputs IS NOT NULL AND outputs <> '{}'::jsonb) OR "
            "(status <> 'succeeded' AND outputs IS NULL)",
            name=op.f("ck_terraform_runs_outputs_state"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "stack_id"],
            ["terraform_stacks.organization_id", "terraform_stacks.id"],
            name=op.f("fk_terraform_run_stack"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_terraform_run_org_id")),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_terraform_runs")),
    )
    op.create_foreign_key(
        op.f("fk_terraform_stack_active_run"),
        "terraform_stacks",
        "terraform_runs",
        ["organization_id", "active_run_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_terraform_runs_due",
        "terraform_runs",
        ["created_at"],
        postgresql_where=sa.text(
            "status IN ('pending', 'running', 'planned', 'approved', 'applying')"
        ),
    )
    op.create_index(
        "uq_terraform_run_active_stack",
        "terraform_runs",
        ["organization_id", "stack_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('pending', 'running', 'planned', 'approved', 'applying')"
        ),
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_terraform_stack_active_run"), "terraform_stacks", type_="foreignkey"
    )
    op.drop_index("uq_terraform_run_active_stack", table_name="terraform_runs")
    op.drop_index("ix_terraform_runs_due", table_name="terraform_runs")
    op.drop_table("terraform_runs")
    op.drop_index("ix_terraform_stacks_organization_id", table_name="terraform_stacks")
    op.drop_table("terraform_stacks")
    op.drop_index(
        "ix_customer_aws_connections_organization_id", table_name="customer_aws_connections"
    )
    op.drop_table("customer_aws_connections")
