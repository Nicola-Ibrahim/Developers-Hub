"""Pure application tests for registration, request acceptance, and scoped reads."""

import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError

from devops_platform.application.projects.get_project.handler import (
    ReadProjectHandler,
)
from devops_platform.application.projects.get_project.query import (
    ReadProject,
)
from devops_platform.application.projects.register_project.command import RegisterProjectCommand
from devops_platform.application.projects.register_project.handler import RegisterProjectHandler
from devops_platform.application.projects.result import (
    EnvironmentDetails,
    ProjectRegistrationDetails,
)
from devops_platform.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from devops_platform.application.resource_management.catalog.handler import ReadCatalogQueryHandler
from devops_platform.application.resource_management.catalog.models import (
    PostgresOption,
    ResourceSize,
)
from devops_platform.application.resource_management.catalog.query import ReadCatalog
from devops_platform.application.resource_management.get_operation.handler import (
    ReadOperationHandler,
)
from devops_platform.application.resource_management.get_operation.query import (
    ReadOperation,
)
from devops_platform.application.resource_management.get_resource.handler import (
    ReadResourceHandler,
)
from devops_platform.application.resource_management.get_resource.query import (
    ReadResource,
)
from devops_platform.application.resource_management.list_resources.handler import (
    ReadResourcesHandler,
)
from devops_platform.application.resource_management.list_resources.query import (
    ReadResources,
)
from devops_platform.application.resource_management.read_models import (
    OperationDetails,
    ResourceDetails,
)
from devops_platform.application.resource_management.submit_database_request.command import (
    DatabaseRequest,
    RequestTemporaryDatabase,
)
from devops_platform.application.resource_management.submit_database_request.handler import (
    RequestTemporaryDatabaseHandler,
)
from devops_platform.application.resource_management.submit_database_request.result import (
    AcceptedDatabaseRequest,
)
from devops_platform.application.shared.dto import AccessContext
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.environment_name import EnvironmentName
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.project_identifier import ProjectIdentifier
from devops_platform.domain.value_objects.project_registration import ProjectRegistration
from devops_platform.domain.value_objects.repository_slug import RepositorySlug
from devops_platform.domain.value_objects.resource_name import ResourceName
from devops_platform.infra.security.fingerprint import Sha256RequestFingerprint

PROJECT_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_PROJECT_ID = UUID("22222222-2222-4222-8222-222222222222")
USER_ID = UUID("33333333-3333-4333-8333-333333333333")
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
        self.project: ProjectRegistrationDetails | None = None
        self.resource: ResourceDetails | None = None
        self.operation: OperationDetails | None = None

    async def register_project(self, command, project_id, team_id):
        self.calls.append(("register_project", command, project_id, team_id))
        return self.project or ProjectRegistrationDetails(
            project_id,
            command.name.value,
            team_id,
            command.owning_team.value,
            command.repository.value,
            True,
            tuple(
                EnvironmentDetails(UUID(int=index + 1), name.value)
                for index, name in enumerate(command.environments)
            ),
        )

    async def find_project(self, project_id):
        self.calls.append(("find_project", project_id))
        return self.project

    async def replay_request(self, access, key, request_hash):
        self.calls.append(("replay_request", access, key, request_hash))
        if self.replay_error is not None:
            raise self.replay_error
        return self.replay

    async def accept_database_request(self, access, lifecycle, key, request_hash):
        self.calls.append(
            (
                "accept_database_request",
                access,
                lifecycle,
                key,
                request_hash,
            )
        )
        return self.accepted

    async def list_resources(self, project_id, after, limit, *, status=None):
        self.calls.append(("list_resources", project_id, after, limit, status))
        return ()

    async def find_resource(self, project_id, resource_id):
        self.calls.append(("find_resource", project_id, resource_id))
        return self.resource

    async def find_operation(self, project_id, operation_id):
        self.calls.append(("find_operation", project_id, operation_id))
        return self.operation


def _access(*scopes: str, project_id: UUID = PROJECT_ID) -> AccessContext:
    return AccessContext(USER_ID, project_id, "developer", frozenset(scopes))


def _command(**overrides) -> DatabaseRequest:
    values = {
        "project_id": PROJECT_ID,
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
    def test_registration_rejects_invalid_registration_values(self) -> None:
        invalid_values = (
            ("demo", "", "org/repo", ("dev",)),
            ("demo", "team", "not-a-repository", ("dev",)),
            ("demo", "team", "org/repo", ()),
            ("demo", "team", "org/repo", ("dev", "dev")),
            ("demo", "team", "org/repo", ("Dev",)),
        )
        for values in invalid_values:
            with self.subTest(values=values), self.assertRaises(DomainError):
                name, team, repository, environments = values
                ProjectRegistration(
                    ProjectIdentifier(name),
                    ProjectIdentifier(team),
                    RepositorySlug(repository),
                    tuple(EnvironmentName(value) for value in environments),
                )

    async def test_valid_registration_passes_canonical_project_and_team_references(self) -> None:
        repository = FakePlatformLedgerRepository()
        command = RegisterProjectCommand(
            name="demo", owning_team="platform", repository="org/demo", environments=("dev", "test")
        )
        registration = ProjectRegistration(
            ProjectIdentifier(command.name),
            ProjectIdentifier(command.owning_team),
            RepositorySlug(command.repository),
            tuple(EnvironmentName(value) for value in command.environments),
        )

        result = await RegisterProjectHandler(repository).execute(registration, PROJECT_ID, TEAM_ID)

        self.assertTrue(result.configured)
        self.assertEqual(
            repository.calls, [("register_project", registration, PROJECT_ID, TEAM_ID)]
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
        service = RequestTemporaryDatabaseHandler(
            repository,
            ApprovedPostgresCatalog(),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
        )

        with self.assertRaises(PlatformRequestError) as caught:
            await service.execute(
                RequestTemporaryDatabase(
                    access=_access("resources:write"),
                    request=_command(),
                    idempotency_key="request-key",
                    now=NOW,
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
        service = RequestTemporaryDatabaseHandler(
            repository,
            ApprovedPostgresCatalog((option,)),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
        )

        result = await service.execute(
            RequestTemporaryDatabase(
                access=_access("resources:write"),
                request=_command(ttl_seconds=3600),
                idempotency_key="key-1",
                now=NOW,
            )
        )

        self.assertEqual(result, repository.accepted)
        accepted = next(call for call in repository.calls if call[0] == "accept_database_request")
        lifecycle = accepted[2]
        self.assertEqual(lifecycle.resource.specification.max_lifetime_seconds, 7200)
        self.assertEqual(lifecycle.resource.specification.cpu_millis, 250)
        self.assertEqual(lifecycle.resource.lease.expires_at, NOW + timedelta(seconds=3600))
        self.assertEqual(lifecycle.resource.installation_id, INSTALLATION_ID)

    async def test_unsupported_version_is_422_without_acceptance(self) -> None:
        option = PostgresOption(requestable=True, unavailable_reason=None)
        repository = FakePlatformLedgerRepository()
        service = RequestTemporaryDatabaseHandler(
            repository,
            ApprovedPostgresCatalog((option,)),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
        )

        with self.assertRaises(PlatformRequestError) as caught:
            await service.execute(
                RequestTemporaryDatabase(
                    access=_access("resources:write"),
                    request=_command(version="99"),
                    idempotency_key="key-1",
                    now=NOW,
                )
            )

        self.assertEqual(caught.exception.status, 422)
        self.assertNotIn("accept_database_request", [call[0] for call in repository.calls])

    async def test_replay_returns_original_ids_before_disabled_catalog_check(self) -> None:
        original = AcceptedDatabaseRequest(UUID(int=101), UUID(int=102))
        repository = FakePlatformLedgerRepository()
        repository.replay = original
        service = RequestTemporaryDatabaseHandler(
            repository,
            ApprovedPostgresCatalog(),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
        )

        result = await service.execute(
            RequestTemporaryDatabase(
                access=_access("resources:write"),
                request=_command(),
                idempotency_key="key-1",
                now=NOW,
            )
        )

        self.assertEqual(result, original)
        self.assertEqual([call[0] for call in repository.calls], ["replay_request"])

    async def test_idempotency_conflict_propagates_without_acceptance(self) -> None:
        repository = FakePlatformLedgerRepository()
        repository.replay_error = PlatformRequestError("idempotency_conflict", "Conflict", 409)
        service = RequestTemporaryDatabaseHandler(
            repository,
            ApprovedPostgresCatalog(),
            Sha256RequestFingerprint(),
            INSTALLATION_ID,
        )

        with self.assertRaises(PlatformRequestError) as caught:
            await service.execute(
                RequestTemporaryDatabase(
                    access=_access("resources:write"),
                    request=_command(),
                    idempotency_key="key-1",
                    now=NOW,
                )
            )

        self.assertEqual(caught.exception.status, 409)
        self.assertNotIn("accept_database_request", [call[0] for call in repository.calls])

    def test_resource_query_bounds_pagination(self) -> None:
        for invalid_limit in (False, True, 0, 101):
            with self.assertRaises(ValidationError):
                ReadResources(
                    access=_access("resources:read"),
                    project_id=PROJECT_ID,
                    after=None,
                    limit=invalid_limit,
                )

    async def test_project_and_resource_reads_hide_other_project_or_missing_records(self) -> None:
        repository = FakePlatformLedgerRepository()
        access = _access("resources:read")

        with self.assertRaises(PlatformRequestError) as project_error:
            await ReadProjectHandler(repository).execute(
                ReadProject(access=access, project_id=OTHER_PROJECT_ID)
            )
        self.assertEqual(repository.calls, [])
        with self.assertRaises(PlatformRequestError):
            await ReadProjectHandler(repository).execute(
                ReadProject(access=access, project_id=PROJECT_ID)
            )
        with self.assertRaises(PlatformRequestError) as resource_error:
            await ReadResourceHandler(repository).execute(
                ReadResource(access=access, resource_id=RESOURCE_ID)
            )
        with self.assertRaises(PlatformRequestError) as operation_error:
            await ReadOperationHandler(repository).execute(
                ReadOperation(access=access, operation_id=OPERATION_ID)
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
                ("find_project", PROJECT_ID),
                ("find_resource", PROJECT_ID, RESOURCE_ID),
                ("find_operation", PROJECT_ID, OPERATION_ID),
            ],
        )

    async def test_list_resources_forwards_only_bounded_page(self) -> None:
        repository = FakePlatformLedgerRepository()

        result = await ReadResourcesHandler(repository).execute(
            ReadResources(
                access=_access("resources:read"),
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
                ReadCatalog(access=_access("catalog:read"))
            )
        )

        self.assertEqual(result.project_id, PROJECT_ID)
        self.assertEqual(len(result.templates), 1)
        self.assertFalse(result.templates[0].requestable)
        self.assertEqual(result.templates[0].template_id, "postgres")


if __name__ == "__main__":
    unittest.main()
