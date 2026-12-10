"""Pure application tests for registration, request acceptance, and scoped reads."""

import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError

from hub.application.interfaces.project_directory import ProjectReferences
from hub.application.projects.create_project.command import CreateProjectCommand
from hub.application.projects.create_project.handler import (
    CreateProjectHandler,
)
from hub.application.projects.get_project.handler import (
    ReadProjectHandler,
)
from hub.application.projects.get_project.query import (
    GetProjectQuery,
)
from hub.application.projects.result import (
    EnvironmentDetails,
    ProjectDetails,
)
from hub.application.projects.update_project.command import UpdateProjectCommand
from hub.application.projects.update_project.handler import UpdateProjectHandler
from hub.application.resources.catalog.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resources.catalog.handler import (
    ReadCatalogQueryHandler,
)
from hub.application.resources.catalog.models import (
    PostgresOption,
    ResourceSize,
)
from hub.application.resources.catalog.query import ListCatalogQuery
from hub.application.resources.get_operation.handler import (
    ReadOperationHandler,
)
from hub.application.resources.get_operation.query import (
    GetOperationQuery,
)
from hub.application.resources.get_resource.handler import (
    ReadResourceHandler,
)
from hub.application.resources.get_resource.query import (
    GetResourceQuery,
)
from hub.application.resources.idempotency import IdempotencyKey
from hub.application.resources.list_resources.handler import (
    ReadResourcesHandler,
)
from hub.application.resources.list_resources.query import (
    ListResourcesQuery,
)
from hub.application.resources.read_models import (
    OperationDetails,
    ResourceDetails,
)
from hub.application.resources.request_database.command import (  # noqa: E501
    DatabaseRequest,
    RequestDatabaseCommand,
)
from hub.application.resources.request_database.handler import (  # noqa: E501
    RequestDatabaseHandler,
)
from hub.application.resources.request_database.result import (
    AcceptedDatabaseRequest,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.domain.resources.capacity import Capacity, ProjectQuotaConfiguration, ResourceAdmission
from hub.domain.resources.resource import ResourceName
from hub.infra.security.fingerprint import Sha256RequestFingerprint
from identity.contracts import AuthenticatedPrincipal

PROJECT_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
USER_ID = UUID("33333333-3333-4333-8333-333333333333")
PRINCIPAL = AuthenticatedPrincipal(USER_ID, UUID("44444444-4444-4444-8444-444444444444"))
TEAM_ID = UUID("44444444-4444-4444-8444-444444444444")
ENVIRONMENT_ID = UUID("55555555-5555-4555-8555-555555555555")
RESOURCE_ID = UUID("66666666-6666-4666-8666-666666666666")
OPERATION_ID = UUID("77777777-7777-4777-8777-777777777777")
INSTALLATION_ID = UUID("88888888-8888-4888-8888-888888888888")
NOW = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)


class FakePlatformLedgerRepository:
    """Record application calls without a database or provisioning provider."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.replay: AcceptedDatabaseRequest | None = None
        self.replay_error: Exception | None = None
        self.accepted = AcceptedDatabaseRequest(RESOURCE_ID, OPERATION_ID)
        self.project: ProjectDetails | None = None
        self.domain_project: Project | None = None
        self.resource: ResourceDetails | None = None
        self.operation: OperationDetails | None = None

    async def get(self, project_id):
        self.calls.append(("get", project_id))
        return self.domain_project

    async def add(self, project):
        self.calls.append(("add", project))
        self.domain_project = project

    async def save(self, project):
        self.calls.append(("save", project))
        self.domain_project = project
        return True

    async def initialize_project_quota(self, project_id, capacity):
        self.calls.append(("initialize_project_quota", project_id, capacity))

    async def current_time(self):
        return NOW

    async def get_project(self, project_id):
        self.calls.append(("get_project", project_id))
        if self.project is not None:
            return self.project
        if self.domain_project is None:
            return None
        return ProjectDetails(
            self.domain_project.id,
            self.domain_project.name.value,
            self.domain_project.owning_team_id,
            self.domain_project.owning_team_name.value
            if self.domain_project.owning_team_name
            else None,
            self.domain_project.configured,
            tuple(
                EnvironmentDetails(item.id, item.name.value)
                for item in self.domain_project.environments
            ),
        )

    async def replay_request(self, *, project_id, actor_id, key, request_hash):
        self.calls.append(("replay_request", project_id, actor_id, key, request_hash))
        if self.replay_error is not None:
            raise self.replay_error
        return self.replay

    async def lock_admission(self, *, project_id, actor_id, resource, key, request_hash):
        self.calls.append(("lock_admission", project_id, actor_id, resource, key, request_hash))
        if self.replay_error is not None:
            raise self.replay_error
        if self.replay is not None:
            return self.replay
        unlimited = Capacity(100, 100000, 100000, 100000)
        empty = Capacity(0, 0, 0, 0)
        return ResourceAdmission(
            project_id,
            resource.environment_id,
            resource.specification.target_id,
            empty,
            unlimited,
            empty,
            unlimited,
            NOW,
        )

    async def accept_database_request(self, *, actor_id, resource, operation, key, request_hash):
        self.calls.append(
            (
                "accept_database_request",
                actor_id,
                resource,
                operation,
                key,
                request_hash,
            )
        )
        return self.accepted

    async def list_resources(self, project_id, after, limit, *, status=None):
        self.calls.append(("list_resources", project_id, after, limit, status))
        return ()

    async def find_resource(self, resource_id):
        self.calls.append(("find_resource", resource_id))
        return self.resource

    async def find_operation(self, operation_id):
        self.calls.append(("find_operation", operation_id))
        return self.operation


def _command(**overrides) -> DatabaseRequest:
    values = {
        "environment_id": ENVIRONMENT_ID,
        "display_name": "feature-db",
        "template_id": "postgres",
        "version": "16",
        "target_id": "local",
        "size_id": "small",
        "ttl_seconds": 1800,
    }
    values.update(overrides)
    return DatabaseRequest(**values)


class RequestApplicationTests(unittest.IsolatedAsyncioTestCase):
    def test_project_rejects_duplicate_environments(self) -> None:
        with self.assertRaises(DomainError):
            Project(
                PROJECT_ID,
                ProjectName("demo"),
                TEAM_ID,
                TeamName("platform"),
                (
                    Environment(ENVIRONMENT_ID, PROJECT_ID, EnvironmentName("dev")),
                    Environment(UUID(int=56), PROJECT_ID, EnvironmentName("dev")),
                ),
                True,
            )

    async def test_create_project_handler_builds_and_persists_project_aggregate(self) -> None:
        repository = FakePlatformLedgerRepository()

        class Directory:
            async def register_references(self, project_name, team_name):
                assert (project_name, team_name) == ("demo", "platform")
                return ProjectReferences(PROJECT_ID, TEAM_ID)

        result = await CreateProjectHandler(
            Directory(), repository, repository, ProjectQuotaConfiguration()
        ).execute(CreateProjectCommand(name="demo", owning_team="platform", environments=("dev",)))

        self.assertTrue(result.configured)
        self.assertEqual(repository.calls[0], ("get", PROJECT_ID))
        self.assertEqual(repository.calls[1][0], "add")
        self.assertEqual(repository.calls[1][1].id, PROJECT_ID)

    async def test_project_rename_preserves_environment_identity_and_configuration(self) -> None:
        repository = FakePlatformLedgerRepository()
        repository.domain_project = Project.register(
            project_id=PROJECT_ID,
            name=ProjectName("old-name"),
            owning_team_id=TEAM_ID,
            owning_team_name=TeamName("platform"),
            environment_names=(EnvironmentName("dev"), EnvironmentName("prod")),
            environment_ids=(UUID(int=81), UUID(int=82)),
        )

        updated = await UpdateProjectHandler(repository).execute(
            UpdateProjectCommand(project_id=PROJECT_ID, name="new-name")
        )

        self.assertEqual(updated.name, "new-name")
        self.assertEqual(
            updated.environments,
            (EnvironmentDetails(UUID(int=81), "dev"), EnvironmentDetails(UUID(int=82), "prod")),
        )
        self.assertTrue(updated.configured)

    async def test_project_update_does_not_upsert_when_aggregate_disappears(self) -> None:
        class MissingOnSave(FakePlatformLedgerRepository):
            async def save(self, project):
                self.calls.append(("save", project))
                return False

        repository = MissingOnSave()
        repository.domain_project = Project.register(
            project_id=PROJECT_ID,
            name=ProjectName("old-name"),
            owning_team_id=TEAM_ID,
            owning_team_name=TeamName("platform"),
            environment_names=(EnvironmentName("dev"),),
            environment_ids=(UUID(int=81),),
        )

        with self.assertRaises(PlatformRequestError):
            await UpdateProjectHandler(repository).execute(
                UpdateProjectCommand(project_id=PROJECT_ID, name="new-name")
            )

    def test_domain_values_reject_invalid_key_and_resource_name(self) -> None:
        invalid = (
            ("bad key", _command()),
            ("valid-key", _command(display_name="  ")),
            ("valid-key", _command(display_name="x" * 101)),
        )
        for key, command in invalid:
            with self.subTest(key=key), self.assertRaises(DomainError):
                IdempotencyKey(key) if key == "bad key" else ResourceName(command.display_name)

    async def test_default_catalog_is_unavailable_and_never_accepts_request(self) -> None:
        repository = FakePlatformLedgerRepository()
        service = RequestDatabaseHandler(
            repository,
            ApprovedPostgresCatalog(),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
            PRINCIPAL,
        )

        with self.assertRaises(PlatformRequestError) as caught:
            await service.execute(
                RequestDatabaseCommand(
                    project_id=PROJECT_ID,
                    request=_command(),
                    idempotency_key="request-key",
                )
            )

        self.assertEqual(caught.exception.status, 503)
        self.assertEqual([call[0] for call in repository.calls], ["replay_request"])

    async def test_supported_option_uses_catalog_limits_and_acceptance_expiry(self) -> None:
        option = PostgresOption(
            version="16",
            size=ResourceSize("small", 250, 512, 1024),
            max_lifetime_seconds=7200,
            requestable=True,
            unavailable_reason=None,
        )
        repository = FakePlatformLedgerRepository()
        service = RequestDatabaseHandler(
            repository,
            ApprovedPostgresCatalog((option,)),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
            PRINCIPAL,
        )

        result = await service.execute(
            RequestDatabaseCommand(
                project_id=PROJECT_ID,
                request=_command(ttl_seconds=3600),
                idempotency_key="key-1",
            )
        )

        self.assertEqual(result, repository.accepted)
        accepted = next(call for call in repository.calls if call[0] == "accept_database_request")
        resource = accepted[2]
        operation = accepted[3]
        self.assertEqual(resource.lease.max_lifetime_seconds, 7200)
        self.assertEqual(resource.specification.cpu_millis, 250)
        self.assertEqual(resource.lease.expires_at, NOW + timedelta(seconds=3600))
        self.assertEqual(resource.installation_id, INSTALLATION_ID)
        self.assertEqual(operation.action, "provision")
        self.assertEqual(operation.resource_id, resource.id)

    async def test_unsupported_version_is_422_without_acceptance(self) -> None:
        option = PostgresOption(requestable=True, unavailable_reason=None)
        repository = FakePlatformLedgerRepository()
        service = RequestDatabaseHandler(
            repository,
            ApprovedPostgresCatalog((option,)),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
            PRINCIPAL,
        )

        with self.assertRaises(PlatformRequestError) as caught:
            await service.execute(
                RequestDatabaseCommand(
                    project_id=PROJECT_ID,
                    request=_command(version="99"),
                    idempotency_key="key-1",
                )
            )

        self.assertEqual(caught.exception.status, 422)
        self.assertNotIn("accept_database_request", [call[0] for call in repository.calls])

    async def test_replay_returns_original_ids_before_disabled_catalog_check(self) -> None:
        original = AcceptedDatabaseRequest(UUID(int=101), UUID(int=102))
        repository = FakePlatformLedgerRepository()
        repository.replay = original
        service = RequestDatabaseHandler(
            repository,
            ApprovedPostgresCatalog(),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
            PRINCIPAL,
        )

        result = await service.execute(
            RequestDatabaseCommand(
                project_id=PROJECT_ID,
                request=_command(),
                idempotency_key="key-1",
            )
        )

        self.assertEqual(result, original)
        self.assertEqual([call[0] for call in repository.calls], ["replay_request"])

    async def test_idempotency_conflict_propagates_without_acceptance(self) -> None:
        repository = FakePlatformLedgerRepository()
        repository.replay_error = PlatformRequestError("idempotency_conflict", "Conflict", 409)
        service = RequestDatabaseHandler(
            repository,
            ApprovedPostgresCatalog(),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
            PRINCIPAL,
        )

        with self.assertRaises(PlatformRequestError) as caught:
            await service.execute(
                RequestDatabaseCommand(
                    project_id=PROJECT_ID,
                    request=_command(),
                    idempotency_key="key-1",
                )
            )

        self.assertEqual(caught.exception.status, 409)
        self.assertNotIn("accept_database_request", [call[0] for call in repository.calls])

    def test_resource_query_bounds_pagination(self) -> None:
        for invalid_limit in (False, True, 0, 101):
            with self.assertRaises(ValidationError):
                ListResourcesQuery(
                    actor_id=USER_ID,
                    project_id=PROJECT_ID,
                    after=None,
                    limit=invalid_limit,
                )

    async def test_project_and_resource_reads_hide_other_project_or_missing_records(self) -> None:
        repository = FakePlatformLedgerRepository()

        with self.assertRaises(PlatformRequestError) as project_error:
            await ReadProjectHandler(repository).execute(
                GetProjectQuery(project_id=OTHER_PROJECT_ID)
            )
        self.assertEqual(repository.calls, [("get_project", OTHER_PROJECT_ID)])
        with self.assertRaises(PlatformRequestError):
            await ReadProjectHandler(repository).execute(GetProjectQuery(project_id=PROJECT_ID))
        with self.assertRaises(PlatformRequestError) as resource_error:
            await ReadResourceHandler(repository).execute(GetResourceQuery(resource_id=RESOURCE_ID))
        with self.assertRaises(PlatformRequestError) as operation_error:
            await ReadOperationHandler(repository).execute(
                GetOperationQuery(operation_id=OPERATION_ID)
            )

        self.assertEqual(
            (
                project_error.exception.status,
                resource_error.exception.status,
                operation_error.exception.status,
            ),
            (404, 404, 404),
        )
        self.assertEqual(
            repository.calls,
            [
                ("get_project", OTHER_PROJECT_ID),
                ("get_project", PROJECT_ID),
                ("find_resource", RESOURCE_ID),
                ("find_operation", OPERATION_ID),
            ],
        )

    async def test_list_resources_forwards_only_bounded_page(self) -> None:
        repository = FakePlatformLedgerRepository()

        result = await ReadResourcesHandler(repository).execute(
            ListResourcesQuery(
                project_id=PROJECT_ID,
                after=RESOURCE_ID,
                limit=100,
            )
        )

        self.assertEqual(result, ())
        self.assertEqual(repository.calls, [("list_resources", PROJECT_ID, RESOURCE_ID, 101, None)])


class CatalogApplicationTests(unittest.TestCase):
    def test_catalog_exposes_default_postgres_as_not_requestable(self) -> None:
        result = asyncio.run(
            ReadCatalogQueryHandler(ApprovedPostgresCatalog()).execute(
                ListCatalogQuery(project_id=PROJECT_ID)
            )
        )

        self.assertEqual(result.project_id, PROJECT_ID)
        self.assertEqual(len(result.templates), 1)
        self.assertFalse(result.templates[0].requestable)
        self.assertEqual(result.templates[0].template_id, "postgres")


if __name__ == "__main__":
    unittest.main()
