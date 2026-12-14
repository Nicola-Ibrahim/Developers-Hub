"""Migration coverage for existing customer project data."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from conftest import migration_config
from sqlalchemy import inspect, text

pytestmark = pytest.mark.postgres


def test_existing_projects_are_backfilled_to_explicit_legacy_organization(
    pre_tenancy_postgres_engine,
):
    owner_id, member_id, team_id, project_id = (uuid4() for _ in range(4))
    organization_id = uuid4()
    created_at = datetime.now(UTC)
    with pre_tenancy_postgres_engine.begin() as connection:
        config = migration_config(connection)
        connection.execute(
            text(
                "INSERT INTO users "
                "(id, username, is_active, created_at, security_version) "
                "VALUES (:id, :username, true, :created_at, 1)"
            ),
            [
                {"id": owner_id, "username": f"legacy-owner-{owner_id}", "created_at": created_at},
                {
                    "id": member_id,
                    "username": f"legacy-member-{member_id}",
                    "created_at": created_at,
                },
            ],
        )
        connection.execute(
            text("INSERT INTO teams (id, name) VALUES (:id, :name)"),
            {"id": team_id, "name": f"legacy-team-{team_id}"},
        )
        connection.execute(
            text(
                "INSERT INTO projects "
                "(id, name, owning_team_id, owning_team_name, configured, created_at) "
                "VALUES (:id, :name, :team_id, :team_name, true, :created_at)"
            ),
            {
                "id": project_id,
                "name": f"legacy-project-{project_id}",
                "team_id": team_id,
                "team_name": f"legacy-team-{team_id}",
                "created_at": created_at,
            },
        )
        connection.execute(
            text(
                "INSERT INTO memberships (user_id, project_id, role) "
                "VALUES (:user, :project, :role)"
            ),
            [
                {"user": owner_id, "project": project_id, "role": "admin"},
                {"user": member_id, "project": project_id, "role": "developer"},
            ],
        )
        config.attributes["legacy_organization"] = {
            "id": organization_id,
            "name": "Existing Customer",
            "owner_user_id": owner_id,
        }
        command.upgrade(config, "head")
        assert (
            connection.scalar(
                text("SELECT organization_id FROM projects WHERE id = :id"), {"id": project_id}
            )
            == organization_id
        )
        assert "teams" not in inspect(connection).get_table_names()
        assert not {
            "owning_team_id",
            "owning_team_name",
            "configured",
        } & {column["name"] for column in inspect(connection).get_columns("projects")}
        assert (
            connection.scalar(
                text(
                    "SELECT role FROM organization_memberships "
                    "WHERE organization_id = :organization_id AND user_id = :owner_id"
                ),
                {"organization_id": organization_id, "owner_id": owner_id},
            )
            == "owner"
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM organization_memberships "
                    "WHERE organization_id = :organization_id AND user_id IN (:owner, :member)"
                ),
                {"organization_id": organization_id, "owner": owner_id, "member": member_id},
            )
            == 2
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM memberships WHERE project_id = :project_id"),
                {"project_id": project_id},
            )
            == 2
        )
        assert connection.execute(
            text("SELECT max_projects, max_members FROM organizations WHERE id = :organization_id"),
            {"organization_id": organization_id},
        ).one() == (None, None)
        connection.execute(
            text(
                "UPDATE organizations SET max_projects = 7, max_members = 15 "
                "WHERE id = :organization_id"
            ),
            {"organization_id": organization_id},
        )
        assert connection.execute(
            text("SELECT max_projects, max_members FROM organizations WHERE id = :organization_id"),
            {"organization_id": organization_id},
        ).one() == (7, 15)
