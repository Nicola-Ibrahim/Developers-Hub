"""Import contracts protect context/layer boundaries, including relative imports."""

import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from api.app import create_app
from backend_settings import BackendSettings
from shared.db.settings import DatabaseSettings

BACKEND = Path(__file__).parents[2]
SRC = BACKEND / "src"
ROOTS = {"api", "identity", "hub", "shared", "worker"}
CONTEXTS = {"identity", "hub"}
RETIRED_ROOTS = {
    "containers",
    "entrypoints",
    "composition",
    "bootstrap",
    "provisioning",
    "platform_runtime",
    "platform_infrastructure",
    "developer_platform",
    "devops_hub",
    "infra",
}
IO_LIBRARIES = {
    "fastapi",
    "starlette",
    "pydantic",
    "pydantic_settings",
    "dishka",
    "sqlalchemy",
    "psycopg",
    "docker",
    "os",
    "pathlib",
    "subprocess",
    "socket",
    "hmac",
    "secrets",
}
# `hashlib` is omitted: SHA-256 configuration and idempotency digests are pure
# deterministic calculations, not infrastructure access.

# Cross-context dependencies of Platform persistence.
PROJECT_MEMBERSHIP_IMPORTS = {
    "hub.infra.persistence.repositories.memberships": {
        "identity.infra.persistence.models.user",
        "identity.infra.persistence.models.user.UserRow",
    },
    "hub.infra.persistence.resource_request_authority": {
        "identity.infra.persistence.models.user",
        "identity.infra.persistence.models.user.UserRow",
    },
}

# These Hub handlers consume only Identity's stable, minimal principal contract.
HUB_IDENTITY_PRINCIPAL_IMPORTS = {
    "hub.application.source_control.connections.authorize",
    "hub.application.source_control.repositories.queries",
    "hub.application.projects.list_projects",
    "hub.application.projects.manage_project_membership",
    "hub.application.resources.request_resource",
    "hub.application.environments.request_preview",
}

# These Taskiq modules are worker-process composition points. They connect the
# shared transport to subdomain-owned task definitions, so they may import the
# task modules without granting shared infrastructure general domain knowledge.
TASKIQ_HOST_COMPOSITION_MODULES = {
    "hub.infra.taskiq_runtime",
    "shared.taskiq.scheduler",
    "shared.taskiq.worker",
    "taskiq_scheduler",
    "taskiq_worker",
}

# These exact shared modules compose providers across bounded contexts. They may
# depend on context infrastructure, but may never import the API composition.
PROCESS_COMPOSITION_MODULES = {"api.composition", "worker.composition"}


def imports(source, module, is_package=False):
    package = module if is_package else module.rpartition(".")[0]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = importlib.util.resolve_name("." * node.level + base, package)
            yield base
            # Include imported submodules/re-exports, not just the parent package.
            yield from (base + "." + alias.name for alias in node.names if alias.name != "*")


def context_name(module):
    if module == "identity" or module.startswith("identity."):
        return "identity"
    if module == "hub" or module.startswith("hub."):
        return "hub"
    return None


def violation(module, target):
    if target in PROJECT_MEMBERSHIP_IMPORTS.get(module, ()):
        return False
    if module in HUB_IDENTITY_PRINCIPAL_IMPORTS and target in {
        "identity.contracts",
        "identity.contracts.AuthenticatedPrincipal",
    }:
        return False
    if module == "identity.application.users.deactivate_user" and target in {
        "hub.contracts",
        "hub.contracts.HubAccountDeactivation",
    }:
        return False
    if (module == "hub.module" or module.startswith("hub.infra.")) and (
        target == "identity.contracts" or target.startswith("identity.contracts.")
    ):
        return False
    if module == "identity.contracts" and target.split(".")[:2] in (
        ["shared", "mediator"],
        ["shared", "result"],
    ):
        return False
    if module == "api.composition" and context_name(target) is not None:
        return False
    if module == "worker.composition" and target.split(".")[0] in {"api", "identity"}:
        return True
    root = module.split(".")[0]
    other = target.split(".")[0]
    target_parts = target.split(".")
    module_parts = module.split(".")
    module_context = context_name(module)
    target_context = context_name(target)
    if module == "shared.taskiq.worker" and (
        target == "backend" or target.startswith(("backend.", "api.composition"))
    ):
        return True
    if module in TASKIQ_HOST_COMPOSITION_MODULES and target_context is not None:
        return False
    if other in RETIRED_ROOTS:
        return True
    if target == "shared.authorization" or target.startswith("shared.authorization."):
        return module_context is not None and module_parts[1:2] in (["application"], ["domain"])
    if module_context:
        layer_parts = module_parts[1:2]
        if module_context == "hub" and target.startswith("identity.contracts"):
            return False  # Identity's published authentication and account contract.
        if (
            module.startswith(module_context + ".infra.provisioning.workers.")
            and other == "backend"
        ):
            return False
        if target in {
            "shared.application.interfaces.unit_of_work",
            "shared.application.interfaces.unit_of_work.UnitOfWork",
            "shared.application.interfaces.readiness",
            "shared.application.interfaces.readiness.ReadinessProbe",
        }:
            return False
        if target == "shared.mediator" or target.startswith("shared.mediator."):
            return False  # Pure cross-context message/handler contract.
        if target == "shared.result" or target.startswith("shared.result."):
            return layer_parts == ["domain"]
        if (target_context is not None and target_context != module_context) or other in {
            "api",
            "backend",
            "containers",
            "entrypoints",
        }:
            return True
        if layer_parts in (["domain"], ["application"]) or module == "identity.contracts":
            if other == "shared" or "infra" in target_parts[1:]:
                return True
            if other in {"secrets", "hmac"} and module in {
                "hub.application.source_control.connections.authorize",
                "hub.application.source_control.connections.complete",
            }:
                return False  # OAuth state and PKCE require secure randomness and comparison.
            if other == "pydantic" and layer_parts == ["application"]:
                return False
            if other in IO_LIBRARIES:
                return True
        if layer_parts == ["infra"]:
            if (target_context is not None and target_context != module_context) or other in {
                "api",
                "backend",
                "containers",
                "entrypoints",
            }:
                return True
            if other == "shared":
                return len(target_parts) > 1 and target_parts[1] not in {
                    "infra",
                    "db",
                    "outbox",
                    "taskiq",
                }
            return False
        return False
    if root == "shared":
        return target_context is not None or other in {
            "api",
            "backend",
            "containers",
            "entrypoints",
        }
    if root == "api":
        if module == "api.composition":
            return other == "worker"
        if target in {
            "shared.application.interfaces.readiness",
            "shared.application.interfaces.readiness.ReadinessProbe",
        }:
            return False
        if target == "shared.mediator" or target.startswith("shared.mediator."):
            return False
        if target == "shared.result" or target.startswith("shared.result."):
            return False
        api_adapters = {
            "api.app",
            "api.composition",
            "api.core.providers",
            "api.health.metrics_adapter",
        }
        if module in api_adapters:
            is_context_infrastructure = target_context is not None and "infra" in target_parts
            if is_context_infrastructure or target.startswith("shared.infra."):
                return False
            if module == "api.app" and target in {
                "shared.db.settings",
                "shared.db.settings.DatabaseSettings",
            }:
                return False
            if module == "api.core.providers" and target in {
                "sqlalchemy.ext.asyncio",
                "sqlalchemy.ext.asyncio.AsyncSession",
                "sqlalchemy.ext.asyncio.async_sessionmaker",
            }:
                return False
            if module == "api.app" and target in {
                "sqlalchemy.ext.asyncio",
                "sqlalchemy.ext.asyncio.AsyncEngine",
            }:
                return False
            if module == "api.app" and other == "backend":
                return False
            if module == "api.health.metrics_adapter" and other in {"dishka", "sqlalchemy"}:
                return False
        return (
            other
            in {
                "shared",
                "backend",
                "containers",
                "entrypoints",
                "sqlalchemy",
                "psycopg",
                "docker",
            }
            or "infra" in target_parts[1:]
        )
    if root == "backend":
        http_bindings = (
            "api.core.providers",
            "api.health.metrics",
            "api.health.metrics_adapter",
            "api.settings.config",
        )
        return other in {"containers", "entrypoints"} or (
            other == "api"
            and (
                module != "backend"
                or not any(
                    target == path or target.startswith(path + ".") or path.startswith(target + ".")
                    for path in http_bindings
                )
            )
        )
    return False


def test_source_import_contracts():
    actual_roots = {
        path.name for path in SRC.iterdir() if path.is_dir() and not path.name.startswith("__")
    }
    assert actual_roots == ROOTS
    assert (SRC / "api" / "composition.py").is_file()
    assert (SRC / "worker" / "composition.py").is_file()
    assert (SRC / "hub").is_dir()
    assert not (SRC / "developers_hub").exists()
    assert not (SRC / "devops_hub").exists()
    assert not any((SRC / root).exists() for root in RETIRED_ROOTS)
    assert not (SRC / "platform.py").exists(), (
        "src/platform.py would shadow Python's platform module"
    )
    import platform

    assert SRC not in Path(platform.__file__).resolve().parents
    for context in CONTEXTS:
        context_path = SRC.joinpath(*context.split("."))
        assert not (context_path / "infra" / "composition").exists()
        assert (context_path / "module.py").is_file()
        assert (context_path / "infra" / "facade.py").is_file()
    sources = {
        "backend_settings": ((SRC / "backend_settings.py").read_text(), False),
    }
    for root in ROOTS:
        for path in (SRC / root).rglob("*.py"):
            parts = path.relative_to(SRC).with_suffix("").parts
            package = parts[-1] == "__init__"
            module = ".".join(parts[:-1] if package else parts)
            sources[module] = (path.read_text(), package)
    assert boundary_failures(sources) == []


def boundary_failures(sources):
    graph = {
        module: set(imports(source, module, package))
        for module, (source, package) in sources.items()
    }
    failures = []
    for origin in sources:
        visited = set()
        pending = list(graph[origin])
        while pending:
            target = pending.pop()
            if target in visited:
                continue
            visited.add(target)
            if violation(origin, target):
                failures.append(f"{origin} -> {target}")
            # Importing a child executes its package initializers. Follow their
            # reexports, but check ordinary modules as their own origins; treating
            # every transitive import as an import by the caller incorrectly makes
            # an HTTP adapter responsible for its dependencies' SQL imports.
            for package, (_, is_package) in sources.items():
                if is_package and (target == package or target.startswith(package + ".")):
                    pending.extend(graph[package])
            origin_context = context_name(origin)
            origin_parts = origin.split(".")
            origin_layer = origin_parts[1:2]
            if origin_context and origin_layer in (["domain"], ["application"]):
                pending.extend(graph.get(target, ()))
    return sorted(failures)


def test_indirect_package_reexport_cannot_smuggle_infrastructure_into_core():
    sources = {
        "identity": ("from .infra.security.opaque_secrets import PepperedTokenHasher", True),
        "identity.application.flow": ("from identity import PepperedTokenHasher", False),
        "identity.infra.security.opaque_secrets": ("import hmac", False),
    }
    failures = boundary_failures(sources)
    assert "identity.application.flow -> identity.infra.security.opaque_secrets" in failures
    assert "identity.application.flow -> hmac" in failures


@pytest.mark.parametrize(
    "module,source,forbidden",
    [
        ("identity.application.flow", "from ..infra import tokens", True),
        ("identity.application.flow", "from ..domain import credentials", False),
        ("identity.application.flow", "from shared.mediator import Command", False),
        ("identity.application.flow", "from pydantic import BaseModel", False),
        ("identity.domain.model", "from pydantic import BaseModel", True),
        ("hub.application.flow", "from identity import contracts", True),
        (
            "api.hub.resources.routes",
            "from hub.infra import persistence",
            True,
        ),
        (
            "backend",
            "from hub.infra import module",
            False,
        ),
        ("shared.infra.database", "import containers.http", True),
        ("identity.contracts", "from .infra import tokens", True),
        ("identity.infra.security.opaque_secrets", "from shared.infra import database", False),
        ("hub.infra.persistence", "from identity.domain import records", True),
        ("identity.infra.persistence", "from .models import UserRow", False),
        ("identity.infra.persistence", "import sqlalchemy", False),
        ("identity.infra.persistence", "from datetime import datetime", False),
        ("identity.infra.persistence", "import shared", False),
        ("identity.infra.persistence", "from shared.outbox import OutboxRepository", False),
        ("identity.application.flow", "from shared.outbox import OutboxRepository", True),
        ("identity.infra.persistence", "from shared.domain import value", True),
        ("identity.infra.persistence", "from api import errors", True),
        ("identity.infra.persistence", "from backend import settings", True),
        (
            "shared.taskiq.scheduler",
            "from hub.infra.provisioning.workers import resource_tasks",
            False,
        ),
        (
            "shared.infra.database",
            "from hub.infra.provisioning.workers import resource_tasks",
            True,
        ),
        (
            "worker.composition",
            "from hub.infra.worker_provider import ResourceWorkerProvider",
            False,
        ),
        (
            "api.composition",
            "from hub.module import HubModule",
            False,
        ),
        (
            "api.composition",
            "from api.core.providers import APIProvider",
            False,
        ),
        ("worker.composition", "from api.app import create_app", True),
        (
            "shared.application.interfaces.example",
            "from hub.module import HubModule",
            True,
        ),
        ("shared.taskiq.scheduler", "from api.composition import make_api_container", True),
    ],
)
def test_checker_resolves_relative_imports_and_reexports(module, source, forbidden):
    assert any(violation(module, target) for target in imports(source, module)) is forbidden


def test_application_packages_import_without_io_frameworks_or_other_contexts():
    # Independent interpreters prevent previously loaded modules from hiding a leak.
    for context in ("identity", "hub"):
        script = """
import importlib.abc,sys
sys.path.insert(0,sys.argv[1])
class DenyIO(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if any(
            fullname == name or fullname.startswith(name + ".")
            for name in sys.argv[3].split(",")
        ):
            raise AssertionError('Forbidden dependency: '+fullname)
sys.meta_path.insert(0,DenyIO())
if sys.argv[2]=='identity':
    import identity.application.authentication.login
    import identity.application.sessions.revoke_session
else:
    import hub.application.resources.catalog
    import hub.domain
"""
        # Pydantic uses stdlib modules such as secrets internally. The import
        # graph check above still restricts their use in application source.
        denied = (IO_LIBRARIES - sys.stdlib_module_names - {"pydantic"}) | (CONTEXTS - {context})
        subprocess.run(
            [sys.executable, "-I", "-c", script, str(SRC), context, ",".join(sorted(denied))],
            check=True,
            capture_output=True,
            text=True,
        )


def test_public_openapi_matches_versioned_ledger_contract():
    expected = json.loads((BACKEND / "tests/contracts/openapi.json").read_text())
    backend_settings = BackendSettings(token_pepper="baseline-test-pepper-" * 3)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost:1/devops_hub_test"
    )
    assert create_app(backend_settings, database_settings=database_settings).openapi() == expected


def test_initial_migration_is_explicit_snapshot():
    migration_paths = {
        path.name: path.read_text() for path in (BACKEND / "migrations/versions").glob("*.py")
    }
    assert set(migration_paths) == {
        "c240d991a1c6_initial_schema.py",
        "47e65e985b56_add_transactional_outbox.py",
        "8d72ac019e40_platform_integrations.py",
        "3c719e4a6b22_external_delivery.py",
        "71e63b29f0c4_remove_persistent_activity.py",
        "2a9c6e14b7d3_remove_personal_api_tokens.py",
        "91dc3a7b2f10_remove_selected_project_from_sessions.py",
        "4f7c92d18a63_identity_vocabulary.py",
        "5b91e430c2a1_rename_operation_revision_to_generation.py",
        "8c41d7a2e650_password_setup_invalidation.py",
        "c6a902d813fe_build_aggregate.py",
        "d86f2a9c31b0_resource_deletion_confirmation_state.py",
        "ea2b41c9d630_resource_failure_state.py",
        "5ea31c9d4b20_persist_environment_deployments.py",
        "d402e7a5f16c_project_environment_lifetime.py",
        "47b13d0e9a2c_fence_build_worker_claims.py",
        "6f14c9a2b803_retain_disconnected_connectors.py",
        "8b104f3d9c62_retain_disconnected_repositories.py",
        "af21b7c9d630_persist_build_context.py",
        "c2f71d8a4b09_scope_repository_connector_project.py",
        "1d98c3f6a072_deployment_worker_claims.py",
        "20b9d1c6a4ef_index_deployments_by_target.py",
        "32c7e9f1a4b0_track_preview_build_state.py",
        "5a8b21d6f430_track_preview_pull_requests.py",
        "9c47e1a2d806_environment_database_version.py",
        "b1c6e8d4207a_environment_deployment_specification.py",
        "c3f91a7e2b64_store_bounded_build_execution_logs.py",
        "d7a1f2c9b603_store_deployment_execution_logs.py",
        "91f26a8c4d30_rename_connector_credential_ciphertext.py",
        "f2a9c071d843_require_deleted_resources_without_failure.py",
        "e4b85c2a9170_scope_repository_access_memberships.py",
        "3ad7f41c9e20_organization_tenancy.py",
        "72f1c84bd609_add_project_services.py",
        "8d9f3c1a6b27_pin_service_configuration_to_builds.py",
        "91d7c2a4e6f8_environment_lifetime_modes.py",
        "3c7a91f4b2d8_customer_vps_targets.py",
        "4d8e2f6a1b93_durable_server_verifications.py",
        "5a1c8b3e7d20_durable_server_configurations.py",
        "6b3f2a9d8c10_persist_project_onboarding.py",
        "7c4e1b9a2d60_persist_configuration_pull_requests.py",
        "9af2c17d3e50_accept_merged_configuration.py",
        "a6b0d1e4c832_persist_blueprint_host_fingerprints.py",
        "b17e3c9a6d42_organization_admission_limits.py",
        "c2d3e4f5a6b7_external_build_execution.py",
        "d3e4f5a6b7c8_confirm_external_build_cancellation.py",
        "e57a9c31d4b8_bind_persistent_environments_to_customer_servers.py",
        "f38c1a7d9e20_record_configured_customer_delivery.py",
        "0b6f2d9a41c8_support_persistent_deployments.py",
        "1f0a8c6d3e29_track_active_service_releases.py",
        "2c9e8a4d1f70_disconnect_customer_delivery.py",
        "af7c3019e2b4_add_customer_terraform_stacks.py",
        "b2d8e6a14c39_add_dedicated_deployment_credentials.py",
        "6ce4b5a2d109_bind_resources_to_project_environments.py",
        "91f0ca6d2e83_scope_idempotency_to_project_resource.py",
        "ab92f16c4d30_remove_legacy_project_teams.py",
        "c48d2a7f1e63_record_hosting_completion.py",
        "1c4d7e9a2b60_optional_external_deployment_target.py",
        "47b2c8a9d013_order_active_releases_by_acceptance.py",
        "5fd8a132c9e4_durable_source_preparations.py",
        "8b7d2f4c1a90_link_onboarding_to_source_revision.py",
        "ab41d9e05c22_github_installations_only.py",
    }

    initial = migration_paths["c240d991a1c6_initial_schema.py"]
    assert "down_revision: str | Sequence[str] | None = None" in initial
    assert initial.count("op.create_table(") == 25
    assert "op.drop_table(" in initial
    assert "CREATE TRIGGER operations_state_changed" in initial
    assert "create_all(" not in initial
    assert "drop_all(" not in initial
    assert "registered_metadata" not in initial
    repository_access_scope = migration_paths["e4b85c2a9170_scope_repository_access_memberships.py"]
    assert 'down_revision: str | Sequence[str] | None = "f2a9c071d843"' in repository_access_scope
    assert "fk_repository_access_membership_project" in repository_access_scope
    assert "DELETE FROM repository_accesses" in repository_access_scope
    connector_scope = migration_paths["c2f71d8a4b09_scope_repository_connector_project.py"]
    assert 'down_revision: str | Sequence[str] | None = "af21b7c9d630"' in connector_scope
    assert '"fk_repository_connector_project"' in connector_scope
    assert '["project_id", "connector_id"]' in connector_scope
    deployment_claims = migration_paths["1d98c3f6a072_deployment_worker_claims.py"]
    assert 'down_revision: str | Sequence[str] | None = "c2f71d8a4b09"' in deployment_claims
    assert '"ck_deployments_worker_claim"' in deployment_claims
    build_claims = migration_paths["47b13d0e9a2c_fence_build_worker_claims.py"]
    assert 'down_revision: str | Sequence[str] | None = "d402e7a5f16c"' in build_claims
    assert "claim_token = gen_random_uuid()" in build_claims
    organization_limits = migration_paths["b17e3c9a6d42_organization_admission_limits.py"]
    assert 'down_revision: str | Sequence[str] | None = "a6b0d1e4c832"' in organization_limits
    assert 'sa.Column("max_projects", sa.Integer(), nullable=True)' in organization_limits
    assert 'sa.Column("max_members", sa.Integer(), nullable=True)' in organization_limits
    active_releases = migration_paths["1f0a8c6d3e29_track_active_service_releases.py"]
    assert 'down_revision: str | Sequence[str] | None = "0b6f2d9a41c8"' in active_releases
    assert '"active_service_releases"' in active_releases
    assert "d.ready_at DESC" in active_releases
    delivery_disconnect = migration_paths["2c9e8a4d1f70_disconnect_customer_delivery.py"]
    assert 'down_revision: str | Sequence[str] | None = "1f0a8c6d3e29"' in delivery_disconnect
    assert "delivery_disconnecting" in delivery_disconnect
    assert "delivery_configuring" in delivery_disconnect
    resource_environment_scope = migration_paths[
        "6ce4b5a2d109_bind_resources_to_project_environments.py"
    ]
    assert 'down_revision: str | Sequence[str] | None = "b2d8e6a14c39"' in (
        resource_environment_scope
    )
    assert '"fk_resource_project_environment"' in resource_environment_scope
    assert "environment.project_id <> resource.project_id" in resource_environment_scope
    idempotency_scope = migration_paths["91f0ca6d2e83_scope_idempotency_to_project_resource.py"]
    assert 'down_revision: str | Sequence[str] | None = "6ce4b5a2d109"' in idempotency_scope
    assert '"fk_idempotency_project_resource"' in idempotency_scope
    assert '"fk_idempotency_resource_operation"' in idempotency_scope
    legacy_project_cleanup = migration_paths["ab92f16c4d30_remove_legacy_project_teams.py"]
    assert 'down_revision: str | Sequence[str] | None = "91f0ca6d2e83"' in legacy_project_cleanup
    assert 'op.drop_table("teams")' in legacy_project_cleanup

    outbox = migration_paths["47e65e985b56_add_transactional_outbox.py"]
    assert re.search(r"revision: str = ['\"]47e65e985b56['\"]", outbox)
    assert re.search(
        r"down_revision: str \| Sequence\[str\] \| None = ['\"]c240d991a1c6['\"]",
        outbox,
    )
    assert re.search(r"op.create_table\(\s*['\"]outbox_messages['\"]", outbox)

    integrations = migration_paths["8d72ac019e40_platform_integrations.py"]
    assert re.search(r"revision: str = ['\"]8d72ac019e40['\"]", integrations)
    assert "connected_repositories" in integrations
    assert "repository_accesses" in integrations

    delivery = migration_paths["3c719e4a6b22_external_delivery.py"]
    assert re.search(r"revision: str = ['\"]3c719e4a6b22['\"]", delivery)
    assert "workflow_runs" not in delivery
    assert '"deployments"' not in delivery
    assert "project_registrations" in delivery
    assert "application_delivery_steps" in delivery

    token_removal = migration_paths["2a9c6e14b7d3_remove_personal_api_tokens.py"]
    assert re.search(r"revision: str = ['\"]2a9c6e14b7d3['\"]", token_removal)
    assert re.search(
        r"down_revision: str \| Sequence\[str\] \| None = ['\"]71e63b29f0c4['\"]", token_removal
    )
    assert 'op.drop_table("api_tokens")' in token_removal
