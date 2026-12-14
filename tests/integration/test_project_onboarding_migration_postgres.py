"""Backfill existing projects to durable onboarding drafts."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from conftest import migration_config
from sqlalchemy import text

pytestmark = pytest.mark.postgres


def test_existing_tenant_projects_receive_draft_onboarding_rows(pre_tenancy_postgres_engine):
    user_id, organization_id, project_id = uuid4(), uuid4(), uuid4()
    created_at = datetime.now(UTC)
    with pre_tenancy_postgres_engine.begin() as connection:
        config = migration_config(connection)
        connection.execute(
            text(
                "INSERT INTO users (id, username, is_active, created_at, security_version) "
                "VALUES (:id, :username, true, :created_at, 1)"
            ),
            {
                "id": user_id,
                "username": f"onboarding-owner-{user_id}",
                "created_at": created_at,
            },
        )
        config.attributes["legacy_organization"] = {
            "id": organization_id,
            "name": "Onboarding Migration Test",
            "owner_user_id": user_id,
        }
        command.upgrade(config, "5a1c8b3e7d20")
        connection.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, created_at) "
                "VALUES (:id, :organization_id, :name, :created_at)"
            ),
            {
                "id": project_id,
                "organization_id": organization_id,
                "name": f"onboarding-project-{project_id}",
                "created_at": created_at,
            },
        )

        command.upgrade(config, "head")

        source_preparation_table = connection.execute(
            text("SELECT to_regclass(current_schema() || '.source_preparations') IS NOT NULL")
        ).scalar_one()
        assert source_preparation_table is True
        source_preparation_constraints = connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_constraint c "
                "JOIN pg_class t ON t.oid = c.conrelid "
                "WHERE t.relname = 'source_preparations' "
                "AND c.conname IN ('ck_source_preparations_status_value', "
                "'ck_source_preparations_counter_state', "
                "'fk_source_preparation_repository_project', "
                "'fk_source_preparations_project_id_projects')"
            )
        ).scalar_one()
        assert source_preparation_constraints == 4

        source_revision_constraints = connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_constraint c "
                "JOIN pg_class t ON t.oid = c.conrelid "
                "WHERE t.relname = 'project_onboardings' AND c.conname IN "
                "('ck_project_onboardings_source_revision_state', "
                "'fk_onboarding_source_preparation_project')"
            )
        ).scalar_one()
        assert source_revision_constraints == 2
        source_revision_columns = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND "
                "((table_name = 'source_preparations' AND column_name IN "
                "('application_module', 'dependency_manifest_path')) OR "
                "(table_name = 'project_onboardings' AND column_name IN "
                "('source_preparation_id', 'source_commit_sha')))"
            )
        ).scalar_one()
        assert source_revision_columns == 4

        row = connection.execute(
            text(
                "SELECT organization_id, stage, revision, blueprint_id, parameters, "
                "configuration_pull_request_number, configuration_branch, "
                "source_preparation_id, source_commit_sha "
                "FROM project_onboardings WHERE project_id = :project_id"
            ),
            {"project_id": project_id},
        ).one()
        assert row.organization_id == organization_id
        assert row.stage == "draft"
        assert row.revision == 0
        assert row.blueprint_id is None
        assert row.parameters is None
        assert row.configuration_pull_request_number is None
        assert row.configuration_branch is None
        assert row.source_preparation_id is None
        assert row.source_commit_sha is None


def test_existing_blueprint_selections_backfill_fingerprints_and_hosting_completion(
    pre_tenancy_postgres_engine,
):
    user_id, organization_id, project_id = uuid4(), uuid4(), uuid4()
    service_id, repository_id, connector_id = uuid4(), uuid4(), uuid4()
    development_id, production_id = uuid4(), uuid4()
    development_server_id, production_server_id = uuid4(), uuid4()
    build_id, deployment_id, artifact_id = uuid4(), uuid4(), uuid4()
    later_development_deployment_id = uuid4()
    created_at = datetime.now(UTC)
    development_fingerprint = "SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    production_fingerprint = "SHA256:BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"

    with pre_tenancy_postgres_engine.begin() as connection:
        config = migration_config(connection)
        connection.execute(
            text(
                "INSERT INTO users (id, username, is_active, created_at, security_version) "
                "VALUES (:id, :username, true, :created_at, 1)"
            ),
            {
                "id": user_id,
                "username": f"onboarding-host-key-{user_id}",
                "created_at": created_at,
            },
        )
        config.attributes["legacy_organization"] = {
            "id": organization_id,
            "name": "Host Key Migration Test",
            "owner_user_id": user_id,
        }
        command.upgrade(config, "5a1c8b3e7d20")
        connection.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, created_at) "
                "VALUES (:id, :organization_id, :name, :created_at)"
            ),
            {
                "id": project_id,
                "organization_id": organization_id,
                "name": f"host-key-project-{project_id}",
                "created_at": created_at,
            },
        )
        command.upgrade(config, "9af2c17d3e50")

        connection.execute(
            text(
                "INSERT INTO platform_connectors "
                "(id, project_id, provider, external_account_id, credential_ciphertext, "
                "credential_key_id, connected_by, connected, created_at) "
                "VALUES (:id, :project_id, 'github', 'account', :ciphertext, 'key-v1', "
                ":user_id, true, :created_at)"
            ),
            {
                "id": connector_id,
                "project_id": project_id,
                "ciphertext": b"ciphertext",
                "user_id": user_id,
                "created_at": created_at,
            },
        )
        connection.execute(
            text(
                "INSERT INTO connected_repositories "
                "(id, project_id, connector_id, provider, provider_repository_id, slug, "
                "web_url, default_branch, connected, connected_at) VALUES (:id, :project_id, "
                ":connector_id, 'github', 'repo-id', 'owner/repo', "
                "'https://github.com/owner/repo', "
                "'main', true, :created_at)"
            ),
            {
                "id": repository_id,
                "project_id": project_id,
                "connector_id": connector_id,
                "created_at": created_at,
            },
        )
        connection.execute(
            text(
                "INSERT INTO services (id, project_id, repository_id, service_name, "
                "configuration_revision, specification, created_at, updated_at) VALUES "
                "(:id, :project_id, :repository_id, 'api', 1, '{}', :created_at, :created_at)"
            ),
            {
                "id": service_id,
                "project_id": project_id,
                "repository_id": repository_id,
                "created_at": created_at,
            },
        )
        for environment_id, name in (
            (development_id, "development"),
            (production_id, "production"),
        ):
            connection.execute(
                text(
                    "INSERT INTO project_environments (id, project_id, name, lifetime, "
                    "maximum_lifetime_seconds) VALUES (:id, :project_id, :name, 'persistent', NULL)"
                ),
                {"id": environment_id, "project_id": project_id, "name": name},
            )
        for server_id, name, fingerprint in (
            (development_server_id, "development", development_fingerprint),
            (production_server_id, "production", production_fingerprint),
        ):
            connection.execute(
                text(
                    "INSERT INTO customer_vps (id, organization_id, name, hostname, port, "
                    "username, host_key_fingerprint, status, version, created_at, verified_at, "
                    "inspection, credential_ciphertext, credential_key_id) VALUES "
                    "(:id, :organization_id, :name, 'server.example.com', 22, 'deploy', "
                    ":fingerprint, 'verified', 1, :created_at, :created_at, '{}', "
                    ":ciphertext, 'key-v1')"
                ),
                {
                    "id": server_id,
                    "organization_id": organization_id,
                    "name": name,
                    "fingerprint": fingerprint,
                    "created_at": created_at,
                    "ciphertext": b"ciphertext",
                },
            )

        connection.execute(
            text(
                "UPDATE project_onboardings SET stage = 'blueprint_selected', revision = 1, "
                "blueprint_id = 'fastapi-vps-postgresql', blueprint_version = '1.0.0', "
                "service_id = :service_id, development_environment_id = :development_id, "
                "production_environment_id = :production_id, "
                "development_server_id = :development_server_id, "
                "production_server_id = :production_server_id, "
                "parameters = jsonb_build_object('development_domain', :development_domain, "
                "'production_domain', :production_domain) "
                "WHERE project_id = :project_id"
            ),
            {
                "project_id": project_id,
                "service_id": service_id,
                "development_id": development_id,
                "production_id": production_id,
                "development_server_id": development_server_id,
                "production_server_id": production_server_id,
                "development_domain": "dev.example.com",
                "production_domain": "app.example.com",
            },
        )

        command.upgrade(config, "ab92f16c4d30")
        connection.execute(
            text(
                "UPDATE project_onboardings SET stage = 'delivery_configured', revision = 4, "
                "configuration_pull_request_number = 1, "
                "configuration_branch = 'developers-hub/config', "
                "configuration_pull_request_url = 'https://github.com/owner/repo/pull/1', "
                "configuration_head_commit_sha = :head_sha WHERE project_id = :project_id"
            ),
            {"head_sha": "d" * 40, "project_id": project_id},
        )
        connection.execute(
            text(
                "INSERT INTO builds (id, project_id, repository_id, service_id, "
                "service_configuration_revision, service_configuration, target_id, "
                "execution_strategy, external_workflow_run_id, source_commit_sha, "
                "configuration_digest, architecture, dockerfile_path, build_context, status, "
                "generation, version, attempts, created_at, started_at, completed_at, "
                "provider_reference, claim_token, claim_expires_at, artifact_id, "
                "artifact_registry, artifact_repository, artifact_digest, artifact_created_at, "
                "failure_code) VALUES (:id, :project_id, :repository_id, :service_id, 1, '{}', "
                "'github-actions', 'customer_github_actions', '1001', :source_sha, :config_digest, "
                "'linux_amd64', 'Dockerfile', '.', 'succeeded', 1, 3, 1, :created_at, "
                ":started_at, :ready_at, 'github-actions-build', NULL, NULL, :artifact_id, "
                "'ghcr.io', 'owner/repo', :artifact_digest, :ready_at, NULL)"
            ),
            {
                "id": build_id,
                "project_id": project_id,
                "repository_id": repository_id,
                "service_id": service_id,
                "source_sha": "a" * 40,
                "config_digest": "b" * 64,
                "created_at": created_at,
                "started_at": created_at,
                "ready_at": created_at,
                "artifact_id": artifact_id,
                "artifact_digest": "sha256:" + "c" * 64,
            },
        )
        connection.execute(
            text(
                "INSERT INTO deployments (id, project_id, environment_id, "
                "project_environment_id, repository_id, build_id, target_id, artifact, "
                "specification, status, generation, version, attempts, created_at, started_at, "
                "endpoint_observed_at, ready_at, completed_at, deletion_requested_at, deleted_at, "
                "provider_reference, claim_token, claim_expires_at, endpoint_url, "
                "routing_reference, failure_code, execution_strategy, external_workflow_run_id, "
                "next_observation_at) VALUES (:id, :project_id, NULL, :environment_id, "
                ":repository_id, :build_id, 'github-actions', '{}'::jsonb, '{}'::jsonb, 'ready', "
                "1, 4, 1, :created_at, :started_at, :endpoint_at, :ready_at, NULL, NULL, NULL, "
                "'github-actions-deployment', NULL, NULL, 'https://app.example.com', "
                ":routing_reference, NULL, 'customer_github_actions', '2001', NULL)"
            ),
            {
                "id": deployment_id,
                "project_id": project_id,
                "environment_id": production_id,
                "repository_id": repository_id,
                "build_id": build_id,
                "created_at": created_at,
                "started_at": created_at,
                "endpoint_at": created_at,
                "ready_at": created_at,
                "routing_reference": f"customer:{deployment_id}",
            },
        )
        connection.execute(
            text(
                "INSERT INTO deployments (id, project_id, environment_id, "
                "project_environment_id, repository_id, build_id, target_id, artifact, "
                "specification, status, generation, version, attempts, created_at, started_at, "
                "endpoint_observed_at, ready_at, completed_at, deletion_requested_at, deleted_at, "
                "provider_reference, claim_token, claim_expires_at, endpoint_url, "
                "routing_reference, failure_code, execution_strategy, external_workflow_run_id, "
                "next_observation_at) VALUES (:id, :project_id, NULL, :environment_id, "
                ":repository_id, :build_id, 'github-actions', '{}'::jsonb, '{}'::jsonb, 'ready', "
                "1, 4, 1, :created_at, :started_at, :endpoint_at, :ready_at, NULL, NULL, NULL, "
                "'github-actions-deployment', NULL, NULL, 'https://dev.example.com', "
                ":routing_reference, NULL, 'customer_github_actions', '2002', NULL)"
            ),
            {
                "id": later_development_deployment_id,
                "project_id": project_id,
                "environment_id": development_id,
                "repository_id": repository_id,
                "build_id": build_id,
                "created_at": created_at,
                "started_at": created_at,
                "endpoint_at": created_at,
                "ready_at": created_at + timedelta(minutes=1),
                "routing_reference": f"customer:{later_development_deployment_id}",
            },
        )

        command.upgrade(config, "head")

        customer_deployment_targets = (
            connection.execute(
                text(
                    "SELECT target_id FROM deployments WHERE id IN "
                    "(:production_id, :development_id) ORDER BY id"
                ),
                {
                    "production_id": deployment_id,
                    "development_id": later_development_deployment_id,
                },
            )
            .scalars()
            .all()
        )
        assert customer_deployment_targets == [None, None]
        active_release_times = (
            connection.execute(
                text(
                    "SELECT accepted_at FROM active_service_releases "
                    "WHERE project_id = :project_id ORDER BY environment_id"
                ),
                {"project_id": project_id},
            )
            .scalars()
            .all()
        )
        assert active_release_times == [created_at, created_at]

        parameters = connection.execute(
            text("SELECT parameters FROM project_onboardings WHERE project_id = :project_id"),
            {"project_id": project_id},
        ).scalar_one()
        assert parameters["development_host_key_fingerprint"] == development_fingerprint
        assert parameters["production_host_key_fingerprint"] == production_fingerprint
        completion = connection.execute(
            text(
                "SELECT completed_at, completion_deployment_id, revision "
                "FROM project_onboardings WHERE project_id = :project_id"
            ),
            {"project_id": project_id},
        ).one()
        assert completion.completed_at == created_at
        assert completion.completion_deployment_id == deployment_id
        assert completion.revision == 5
        hosted_environments = connection.execute(
            text(
                "SELECT name, customer_server_id, domain, organization_id "
                "FROM project_environments WHERE project_id = :project_id ORDER BY name"
            ),
            {"project_id": project_id},
        ).all()
        assert hosted_environments == [
            ("development", development_server_id, "dev.example.com", organization_id),
            ("production", production_server_id, "app.example.com", organization_id),
        ]
        assert connection.execute(
            text(
                "SELECT project_id, access_token_ciphertext, credential_key_id "
                "FROM platform_connectors WHERE id = :connector_id"
            ),
            {"connector_id": connector_id},
        ).one() == (project_id, b"ciphertext", "key-v1")
        assert connection.execute(
            text(
                "SELECT project_id, connector_id, provider_repository_id, slug "
                "FROM connected_repositories WHERE id = :repository_id"
            ),
            {"repository_id": repository_id},
        ).one() == (project_id, connector_id, "repo-id", "owner/repo")
        assert connection.execute(
            text(
                "SELECT project_id, repository_id, service_name, configuration_revision "
                "FROM services WHERE id = :service_id"
            ),
            {"service_id": service_id},
        ).one() == (project_id, repository_id, "api", 1)
        assert connection.execute(
            text(
                "SELECT organization_id, host_key_fingerprint, credential_ciphertext "
                "FROM customer_vps WHERE id = :server_id"
            ),
            {"server_id": development_server_id},
        ).one() == (organization_id, development_fingerprint, b"ciphertext")
