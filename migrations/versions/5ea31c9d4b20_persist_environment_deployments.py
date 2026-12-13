"""Persist isolated environment instances and Hub-managed deployments.

Revision ID: 5ea31c9d4b20
Revises: ea2b41c9d630
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5ea31c9d4b20"
down_revision: str | Sequence[str] | None = "ea2b41c9d630"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_project_environment_project_id", "project_environments", ["project_id", "id"]
    )
    op.create_unique_constraint("uq_resource_project_id", "resources", ["project_id", "id"])
    op.create_unique_constraint(
        "uq_build_scope_identity", "builds", ["project_id", "repository_id", "id"]
    )
    op.create_table(
        "environment_instances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("definition_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("source_repository_id", sa.Uuid(), nullable=True),
        sa.Column("source_commit_sha", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleanup_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.CheckConstraint(
            "status IN ('requested','preparing','ready','failed','deleting','deleted')",
            name=op.f("ck_environment_instances_status"),
        ),
        sa.CheckConstraint(
            "generation >= 1 AND version >= 0",
            name=op.f("ck_environment_instances_generation_version"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_environment_instances_lifetime")
        ),
        sa.CheckConstraint(
            "(source_repository_id IS NULL AND source_commit_sha IS NULL) OR "
            "(source_repository_id IS NOT NULL AND source_commit_sha ~ "
            "'^([0-9a-f]{40}|[0-9a-f]{64})$')",
            name=op.f("ck_environment_instances_source_revision"),
        ),
        sa.CheckConstraint(
            "failure_code IS NULL OR failure_code ~ '^[a-z][a-z0-9_]{0,79}$'",
            name=op.f("ck_environment_instances_failure_code"),
        ),
        sa.CheckConstraint(
            "(status = 'failed' AND completed_at IS NOT NULL AND failure_code IS NOT NULL) OR "
            "(status <> 'failed' AND failure_code IS NULL)",
            name=op.f("ck_environment_instances_failure_state"),
        ),
        sa.CheckConstraint(
            "(status IN ('requested','preparing','ready') AND completed_at IS NULL "
            "AND cleanup_requested_at IS NULL) OR "
            "(status = 'failed' AND cleanup_requested_at IS NULL "
            "AND completed_at >= created_at) OR "
            "(status = 'deleting' AND cleanup_requested_at IS NOT NULL "
            "AND completed_at IS NULL) OR "
            "(status = 'deleted' AND cleanup_requested_at IS NOT NULL "
            "AND completed_at >= cleanup_requested_at)",
            name=op.f("ck_environment_instances_lifecycle_timestamps"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_environment_instances_owner_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="RESTRICT",
            name=op.f("fk_environment_instances_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "definition_id"],
            ["project_environments.project_id", "project_environments.id"],
            ondelete="RESTRICT",
            name=op.f("fk_environment_instance_definition"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_repository_id"],
            ["connected_repositories.project_id", "connected_repositories.id"],
            ondelete="RESTRICT",
            name=op.f("fk_environment_instance_repository"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_environment_instances")),
        sa.UniqueConstraint("project_id", "id", name="uq_environment_instance_project_id"),
    )
    op.create_index(
        "ix_environment_instances_expiry", "environment_instances", ["status", "expires_at"]
    )
    op.create_index(
        "ix_environment_instances_project_created",
        "environment_instances",
        ["project_id", "created_at"],
    )
    op.create_table(
        "deployments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("build_id", sa.Uuid(), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=False),
        sa.Column("artifact", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("specification", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("endpoint_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_reference", sa.String(length=255), nullable=True),
        sa.Column("endpoint_url", sa.String(length=2048), nullable=True),
        sa.Column("routing_reference", sa.String(length=200), nullable=True),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.CheckConstraint(
            "status IN ('requested','deploying','verifying','ready','failed','cancelled',"
            "'deleting','deleted')",
            name=op.f("ck_deployments_status"),
        ),
        sa.CheckConstraint(
            "generation >= 1 AND version >= 0 AND attempts >= 0",
            name=op.f("ck_deployments_lifecycle"),
        ),
        sa.CheckConstraint(
            "failure_code IS NULL OR failure_code ~ '^[a-z][a-z0-9_]{0,79}$'",
            name=op.f("ck_deployments_failure_code"),
        ),
        sa.CheckConstraint(
            "(started_at IS NULL AND provider_reference IS NULL) OR "
            "(started_at IS NOT NULL AND provider_reference IS NOT NULL AND attempts >= 1)",
            name=op.f("ck_deployments_provider_execution"),
        ),
        sa.CheckConstraint(
            "(started_at IS NULL OR started_at >= created_at) AND "
            "(endpoint_observed_at IS NULL OR endpoint_observed_at >= started_at) AND "
            "(ready_at IS NULL OR ready_at >= endpoint_observed_at) AND "
            "(completed_at IS NULL OR completed_at >= created_at) AND "
            "(deletion_requested_at IS NULL OR deletion_requested_at >= created_at) AND "
            "(deleted_at IS NULL OR deleted_at >= deletion_requested_at)",
            name=op.f("ck_deployments_lifecycle_timeline"),
        ),
        sa.CheckConstraint(
            "(status = 'requested' AND started_at IS NULL AND provider_reference IS NULL "
            "AND endpoint_observed_at IS NULL AND ready_at IS NULL AND completed_at IS NULL "
            "AND deletion_requested_at IS NULL AND deleted_at IS NULL AND endpoint_url IS NULL "
            "AND routing_reference IS NULL AND failure_code IS NULL) OR "
            "(status = 'deploying' AND started_at IS NOT NULL AND endpoint_observed_at IS NULL "
            "AND ready_at IS NULL AND completed_at IS NULL AND deletion_requested_at IS NULL "
            "AND deleted_at IS NULL AND endpoint_url IS NULL AND routing_reference IS NULL "
            "AND failure_code IS NULL) OR "
            "(status = 'verifying' AND started_at IS NOT NULL AND endpoint_observed_at IS NOT NULL "
            "AND ready_at IS NULL AND completed_at IS NULL AND deletion_requested_at IS NULL "
            "AND deleted_at IS NULL AND endpoint_url IS NOT NULL AND routing_reference IS NOT NULL "
            "AND failure_code IS NULL) OR "
            "(status = 'ready' AND started_at IS NOT NULL AND endpoint_observed_at IS NOT NULL "
            "AND ready_at IS NOT NULL AND completed_at IS NULL AND deletion_requested_at IS NULL "
            "AND deleted_at IS NULL AND endpoint_url IS NOT NULL AND routing_reference IS NOT NULL "
            "AND failure_code IS NULL) OR "
            "(status = 'failed' AND completed_at IS NOT NULL AND endpoint_observed_at IS NULL "
            "AND ready_at IS NULL AND deletion_requested_at IS NULL AND deleted_at IS NULL "
            "AND endpoint_url IS NULL AND routing_reference IS NULL "
            "AND failure_code IS NOT NULL) OR "
            "(status = 'cancelled' AND completed_at IS NOT NULL "
            "AND endpoint_observed_at IS NULL AND ready_at IS NULL "
            "AND deletion_requested_at IS NULL AND deleted_at IS NULL "
            "AND endpoint_url IS NULL AND routing_reference IS NULL AND failure_code IS NULL) OR "
            "(status = 'deleting' AND deletion_requested_at IS NOT NULL "
            "AND endpoint_observed_at IS NULL AND ready_at IS NULL AND completed_at IS NULL "
            "AND deleted_at IS NULL AND endpoint_url IS NULL AND routing_reference IS NULL "
            "AND failure_code IS NULL) OR "
            "(status = 'deleted' AND deletion_requested_at IS NOT NULL AND deleted_at IS NOT NULL "
            "AND deleted_at >= deletion_requested_at AND endpoint_observed_at IS NULL "
            "AND ready_at IS NULL AND completed_at IS NULL AND endpoint_url IS NULL "
            "AND routing_reference IS NULL AND failure_code IS NULL)",
            name=op.f("ck_deployments_lifecycle_state"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="RESTRICT",
            name=op.f("fk_deployments_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "environment_id"],
            ["environment_instances.project_id", "environment_instances.id"],
            ondelete="RESTRICT",
            name=op.f("fk_deployment_environment"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "repository_id", "build_id"],
            ["builds.project_id", "builds.repository_id", "builds.id"],
            ondelete="RESTRICT",
            name=op.f("fk_deployment_build"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployments")),
        sa.UniqueConstraint("project_id", "environment_id", "id", name="uq_deployment_environment"),
    )
    op.create_index("ix_deployments_project_created", "deployments", ["project_id", "created_at"])
    op.create_index(
        "ix_deployments_environment_status", "deployments", ["environment_id", "status"]
    )
    op.create_table(
        "environment_instance_resources",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("ready", sa.Boolean(), nullable=False),
        sa.Column("cleanup_pending", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "NOT (ready AND cleanup_pending)",
            name=op.f("ck_environment_instance_resources_lifecycle_facts"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "environment_id"],
            ["environment_instances.project_id", "environment_instances.id"],
            ondelete="CASCADE",
            name=op.f("fk_environment_resource_instance"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "resource_id"],
            ["resources.project_id", "resources.id"],
            ondelete="RESTRICT",
            name=op.f("fk_environment_resource_resource"),
        ),
        sa.PrimaryKeyConstraint(
            "project_id",
            "environment_id",
            "resource_id",
            name=op.f("pk_environment_instance_resources"),
        ),
    )
    op.create_index(
        "ix_environment_instance_resources_project",
        "environment_instance_resources",
        ["project_id", "environment_id"],
    )
    op.create_table(
        "environment_instance_deployments",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("deployment_id", sa.Uuid(), nullable=False),
        sa.Column("ready", sa.Boolean(), nullable=False),
        sa.Column("cleanup_pending", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "NOT (ready AND cleanup_pending)",
            name=op.f("ck_environment_instance_deployments_lifecycle_facts"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "environment_id"],
            ["environment_instances.project_id", "environment_instances.id"],
            ondelete="CASCADE",
            name=op.f("fk_environment_deployment_instance"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "environment_id", "deployment_id"],
            ["deployments.project_id", "deployments.environment_id", "deployments.id"],
            ondelete="RESTRICT",
            name=op.f("fk_environment_deployment_deployment"),
        ),
        sa.PrimaryKeyConstraint(
            "project_id",
            "environment_id",
            "deployment_id",
            name=op.f("pk_environment_instance_deployments"),
        ),
    )
    op.create_index(
        "ix_environment_instance_deployments_project",
        "environment_instance_deployments",
        ["project_id", "environment_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_environment_instance_deployments_project",
        table_name="environment_instance_deployments",
    )
    op.drop_table("environment_instance_deployments")
    op.drop_index(
        "ix_environment_instance_resources_project", table_name="environment_instance_resources"
    )
    op.drop_table("environment_instance_resources")
    op.drop_index("ix_deployments_environment_status", table_name="deployments")
    op.drop_index("ix_deployments_project_created", table_name="deployments")
    op.drop_table("deployments")
    op.drop_index("ix_environment_instances_project_created", table_name="environment_instances")
    op.drop_index("ix_environment_instances_expiry", table_name="environment_instances")
    op.drop_table("environment_instances")
    op.drop_constraint("uq_build_scope_identity", "builds", type_="unique")
    op.drop_constraint("uq_resource_project_id", "resources", type_="unique")
    op.drop_constraint("uq_project_environment_project_id", "project_environments", type_="unique")
