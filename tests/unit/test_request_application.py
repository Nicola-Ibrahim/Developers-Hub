"""Pure application tests for registration, request acceptance, and scoped reads."""

import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError

from hub.application.interfaces.resources import ResourceRequestReplay
from hub.application.projects.create_project import (
    CreateProjectCommand,
    CreateProjectHandler,
)
from hub.application.projects.get_project import (
    GetProjectHandler,
    GetProjectQuery,
    GetProjectResult,
    ProjectEnvironmentResult,
)
from hub.application.projects.update_environment_policy import (
    UpdateEnvironmentPolicyCommand,
    UpdateEnvironmentPolicyHandler,
)
from hub.application.projects.update_project import EnvironmentResult as UpdatedEnvironmentResult
from hub.application.projects.update_project import UpdateProjectCommand, UpdateProjectHandler
from hub.application.resources.catalog import (
    ApprovedResourceCatalog,
    ListCatalogHandler,
    ListCatalogQuery,
    PostgresOption,
    ResourceSize,
    VirtualMachineOption,
)
from hub.application.resources.get_operation import (
    GetOperationHandler,
    GetOperationQuery,
    GetOperationResult,
)
from hub.application.resources.get_resource import (
    GetResourceHandler,
    GetResourceQuery,
    GetResourceResult,
)
from hub.application.resources.idempotency import request_fingerprint
from hub.application.resources.list_resources import (
    ListResourcesHandler,
    ListResourcesQuery,
    ListResourcesResult,
)
from hub.application.resources.request_resource import (  # noqa: E501  # noqa: E501
    AcceptedResourceRequest,
    RequestResourceCommand,
    RequestResourceHandler,
    ResourceRequestInput,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.domain.resources.capacity import Capacity, ProjectQuotaConfiguration, ResourceAdmission
from hub.domain.resources.idempotency import IdempotencyKey
from hub.domain.resources.operation import ResourceOperation
from hub.domain.resources.resource import ResourceName
from hub.domain.resources.specification import VirtualMachineSpecification
from hub.domain.resources.target import (
    InfrastructureProvider,
    InfrastructureTarget,
    TargetCapability,
)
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


def available_local_target(
    provisioning_timeout: timedelta = timedelta(minutes=5),
) -> InfrastructureTarget:
    return InfrastructureTarget(
        id="local",
        name="Local Docker",
        provider=InfrastructureProvider.DOCKER,
        capabilities=frozenset({TargetCapability.POSTGRES_DATABASE}),
        available=True,
        configuration_reference="BACKEND_DOCKER_URL",
        capacity=Capacity(10, 10000, 10737418240, 107374182400),
        provisioning_timeout=provisioning_timeout,
    )


class FakePlatformLedgerRepository:
    """Record application calls without a database or provisioning provider."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.replay: ResourceOperation | None = None
        self.replay_after_admission = False
        self.replay_calls = 0
        self.replay_hash_mismatch = False
        self.replay_operation_missing = False
        self.environment_maximum_lifetime_seconds = 86_400
        self.project: GetProjectResult | None = None
        self.domain_project: Project | None = None
        self.resource: GetResourceResult | None = None
        self.operation: GetOperationResult | None = None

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

    async def initialize_target_quota(self, target_id, capacity):
        self.calls.append(("initialize_target_quota", target_id, capacity))

    async def lock_registration(self, project_name):
        self.calls.append(("lock_registration", project_name))

    async def ensure_team(self, team_name):
        self.calls.append(("ensure_team", team_name))
        return TEAM_ID

    async def get_by_name(self, project_name):
        self.calls.append(("get_by_name", project_name))
        if self.domain_project is not None and self.domain_project.name.value == project_name:
            return self.domain_project
        return None

    async def current_time(self):
        return NOW

    async def get_project(self, project_id):
        self.calls.append(("get_project", project_id))
        if self.project is not None:
            return self.project
        if self.domain_project is None:
            return None
        return GetProjectResult(
            project_id=self.domain_project.id,
            name=self.domain_project.name.value,
            owning_team_id=self.domain_project.owning_team_id,
            owning_team_name=(
                self.domain_project.owning_team_name.value
                if self.domain_project.owning_team_name
                else None
            ),
            configured=self.domain_project.configured,
            environments=tuple(
                ProjectEnvironmentResult(
                    id=item.id,
                    name=item.name.value,
                    maximum_lifetime_seconds=item.maximum_lifetime_seconds,
                )
                for item in self.domain_project.environments
            ),
        )

    async def replay_request(self, *, project_id, actor_id, route, key):
        self.calls.append(("replay_request", project_id, actor_id, route, key))
        self.replay_calls += 1
        if self.replay_after_admission and self.replay_calls == 1:
            return None
        if self.replay is None:
            return None
        replay_hash = "different-request"
        if not self.replay_hash_mismatch:
            replay_hash = request_fingerprint(_command())
        return ResourceRequestReplay(
            request_hash=replay_hash,
            resource_id=self.replay.resource_id,
            operation=None if self.replay_operation_missing else self.replay,
        )

    async def lock_admission(self, *, project_id, resource):
        self.calls.append(("lock_admission", project_id, resource))
        unlimited = Capacity(100, 100000, 100 * 1024**3, 100 * 1024**3)
        empty = Capacity(0, 0, 0, 0)
        return ResourceAdmission(
            project_id=project_id,
            environment_id=resource.environment_id,
            target_id=resource.specification.target_id,
            project_usage=empty,
            project_exists=True,
            project_configured=True,
            environment_exists=True,
            environment_maximum_lifetime_seconds=self.environment_maximum_lifetime_seconds,
            project_limit=unlimited,
            target_usage=empty,
            target_limit=unlimited,
            accepted_at=NOW,
        )

    async def add_resource(self, resource):
        self.calls.append(("add_resource", resource))

    async def add_operation(self, operation, *, created_at):
        self.calls.append(("add_operation", operation, created_at))

    async def reserve_capacity(self, resource):
        self.calls.append(("reserve_capacity", resource))

    async def record_idempotent_request(
        self, *, actor_id, resource, operation_id, route, key, request_hash
    ):
        self.calls.append(
            (
                "record_idempotent_request",
                actor_id,
                resource,
                operation_id,
                route,
                key,
                request_hash,
            )
        )

    async def list_resources(self, project_id, after, limit, *, status=None):
        self.calls.append(("list_resources", project_id, after, limit, status))
        return ListResourcesResult(items=())

    async def find_resource(self, resource_id):
        self.calls.append(("find_resource", resource_id))
        return self.resource

    async def find_operation(self, operation_id):
        self.calls.append(("find_operation", operation_id))
        return self.operation


class FakeResourceOperationScheduler:
    def __init__(self, calls: list[tuple]) -> None:
        self.calls = calls

    async def schedule(self, operation_id, *, available_at):
        self.calls.append(("schedule", operation_id, available_at))


def _request_handler(repository, catalog):
    return RequestResourceHandler(
        repository,
        FakeResourceOperationScheduler(repository.calls),
        catalog,
        INSTALLATION_ID,
        PRINCIPAL,
    )


def _command(**overrides) -> ResourceRequestInput:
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
    return ResourceRequestInput(**values)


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

    def test_equivalent_project_configuration_preserves_environment_identity(self) -> None:
        current = Project.register(
            project_id=PROJECT_ID,
            name=ProjectName("demo"),
            owning_team_id=TEAM_ID,
            owning_team_name=TeamName("platform"),
            environment_names=(EnvironmentName("dev"), EnvironmentName("prod")),
            environment_ids=(UUID(int=101), UUID(int=102)),
        )
        repeated = Project.register(
            project_id=PROJECT_ID,
            name=ProjectName("demo"),
            owning_team_id=TEAM_ID,
            owning_team_name=TeamName("platform"),
            environment_names=(EnvironmentName("prod"), EnvironmentName("dev")),
            environment_ids=(UUID(int=201), UUID(int=202)),
        )

        configured = current.configure(repeated)

        self.assertIs(configured, current)
        self.assertEqual(
            tuple(environment.id for environment in configured.environments),
            (UUID(int=101), UUID(int=102)),
        )

    async def test_create_project_handler_builds_and_persists_project_aggregate(self) -> None:
        repository = FakePlatformLedgerRepository()

        result = await CreateProjectHandler(
            repository, repository, ProjectQuotaConfiguration()
        ).execute(CreateProjectCommand(name="demo", owning_team="platform", environments=("dev",)))

        self.assertTrue(result.configured)
        self.assertEqual(repository.calls[0], ("lock_registration", "demo"))
        self.assertEqual(repository.calls[1], ("get_by_name", "demo"))
        self.assertEqual(repository.calls[2], ("ensure_team", "platform"))
        self.assertEqual(repository.calls[3][0], "add")
        self.assertEqual(repository.calls[3][1].name.value, "demo")

    async def test_repeated_registration_preserves_project_and_environment_ids(self) -> None:
        repository = FakePlatformLedgerRepository()
        handler = CreateProjectHandler(repository, repository, ProjectQuotaConfiguration())
        command = CreateProjectCommand(
            name="demo", owning_team="platform", environments=("dev", "prod")
        )

        first = await handler.execute(command)
        second = await handler.execute(
            CreateProjectCommand(name="demo", owning_team="platform", environments=("prod", "dev"))
        )

        self.assertEqual(first.project_id, second.project_id)
        self.assertEqual(
            tuple(item.id for item in first.environments),
            tuple(item.id for item in second.environments),
        )
        self.assertEqual(sum(call[0] == "add" for call in repository.calls), 1)
        self.assertEqual(sum(call[0] == "save" for call in repository.calls), 0)
        self.assertEqual(sum(call[0] == "ensure_team" for call in repository.calls), 1)

    async def test_project_registration_rejects_changed_configuration(self) -> None:
        repository = FakePlatformLedgerRepository()
        handler = CreateProjectHandler(repository, repository, ProjectQuotaConfiguration())
        await handler.execute(
            CreateProjectCommand(name="demo", owning_team="platform", environments=("dev",))
        )

        with self.assertRaises(HubApplicationError) as error:
            await handler.execute(
                CreateProjectCommand(
                    name="demo", owning_team="platform", environments=("production",)
                )
            )

        self.assertEqual(error.exception.code, "project_already_configured")
        self.assertEqual(sum(call[0] == "save" for call in repository.calls), 0)
        self.assertEqual(sum(call[0] == "ensure_team" for call in repository.calls), 1)

    async def test_project_registration_rejects_changed_owner_without_creating_team(self) -> None:
        repository = FakePlatformLedgerRepository()
        handler = CreateProjectHandler(repository, repository, ProjectQuotaConfiguration())
        await handler.execute(
            CreateProjectCommand(name="demo", owning_team="platform", environments=("dev",))
        )

        with self.assertRaises(HubApplicationError) as error:
            await handler.execute(
                CreateProjectCommand(name="demo", owning_team="another-team", environments=("dev",))
            )

        self.assertEqual(error.exception.code, "project_already_configured")
        self.assertEqual(sum(call[0] == "ensure_team" for call in repository.calls), 1)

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
            (
                UpdatedEnvironmentResult(
                    id=UUID(int=81), name="dev", maximum_lifetime_seconds=86_400
                ),
                UpdatedEnvironmentResult(
                    id=UUID(int=82), name="prod", maximum_lifetime_seconds=86_400
                ),
            ),
        )
        self.assertTrue(updated.configured)

    async def test_environment_lifetime_policy_updates_project_aggregate_and_repository(self):
        repository = FakePlatformLedgerRepository()
        repository.domain_project = Project.register(
            project_id=PROJECT_ID,
            name=ProjectName("demo"),
            owning_team_id=TEAM_ID,
            owning_team_name=TeamName("platform"),
            environment_names=(EnvironmentName("preview"),),
            environment_ids=(ENVIRONMENT_ID,),
        )

        result = await UpdateEnvironmentPolicyHandler(repository).execute(
            UpdateEnvironmentPolicyCommand(
                project_id=PROJECT_ID,
                environment_id=ENVIRONMENT_ID,
                maximum_lifetime_seconds=3600,
            )
        )

        self.assertEqual(result.maximum_lifetime_seconds, 3600)
        self.assertEqual(repository.domain_project.environments[0].maximum_lifetime_seconds, 3600)
        self.assertEqual(sum(call[0] == "save" for call in repository.calls), 1)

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

        with self.assertRaises(HubApplicationError):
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

    def test_request_fingerprint_preserves_the_persisted_json_encoding(self) -> None:
        self.assertEqual(
            request_fingerprint(_command()),
            "d90a995e23348a9c0a94209f182df8201ef9d7e9b138c9e3bc5a9f78a024beb1",
        )
        self.assertEqual(request_fingerprint(_command()), request_fingerprint(_command()))

    async def test_default_catalog_is_unavailable_and_never_accepts_request(self) -> None:
        repository = FakePlatformLedgerRepository()
        service = _request_handler(repository, ApprovedResourceCatalog())

        with self.assertRaises(HubApplicationError) as caught:
            await service.execute(
                RequestResourceCommand(
                    project_id=PROJECT_ID,
                    request=_command(),
                    idempotency_key="request-key",
                )
            )

        self.assertEqual(caught.exception.kind, "unavailable")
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
        service = _request_handler(
            repository, ApprovedResourceCatalog((option,), targets=(available_local_target(),))
        )

        result = await service.execute(
            RequestResourceCommand(
                project_id=PROJECT_ID,
                request=_command(ttl_seconds=3600),
                idempotency_key="key-1",
            )
        )

        resource = next(call[1] for call in repository.calls if call[0] == "add_resource")
        operation = next(call[1] for call in repository.calls if call[0] == "add_operation")
        self.assertEqual(result.resource_id, resource.id)
        self.assertEqual(result.operation_id, operation.id)
        self.assertEqual(result.status, operation.status)
        self.assertEqual(resource.lease.max_lifetime_seconds, 7200)
        self.assertEqual(resource.specification.cpu_millis, 250)
        self.assertEqual(resource.lease.expires_at, NOW + timedelta(seconds=3600))
        self.assertEqual(resource.installation_id, INSTALLATION_ID)
        self.assertEqual(operation.action, "provision")
        self.assertEqual(operation.resource_id, resource.id)
        self.assertEqual(
            [call[0] for call in repository.calls[-5:]],
            [
                "add_resource",
                "add_operation",
                "reserve_capacity",
                "record_idempotent_request",
                "schedule",
            ],
        )
        target_initialization = next(
            call for call in repository.calls if call[0] == "initialize_target_quota"
        )
        self.assertEqual(target_initialization[1], "local")
        self.assertEqual(target_initialization[2], available_local_target().capacity)

    async def test_resource_operation_uses_target_provisioning_deadline(self) -> None:
        timeout = timedelta(hours=2)
        repository = FakePlatformLedgerRepository()
        target = available_local_target(provisioning_timeout=timeout)
        option = PostgresOption(
            version="16",
            size=ResourceSize("small", 250, 512, 1024),
            requestable=True,
            unavailable_reason=None,
        )
        service = _request_handler(
            repository, ApprovedResourceCatalog((option,), targets=(target,))
        )

        await service.execute(
            RequestResourceCommand(
                project_id=PROJECT_ID,
                request=_command(),
                idempotency_key="long-provision-key",
            )
        )

        operation = next(call[1] for call in repository.calls if call[0] == "add_operation")
        self.assertEqual(operation.deadline_at, NOW + timeout)

    async def test_environment_lifetime_caps_resource_lease_and_rejects_long_ttl(self) -> None:
        option = PostgresOption(
            version="16",
            size=ResourceSize("small", 250, 512, 1024),
            max_lifetime_seconds=7200,
            requestable=True,
            unavailable_reason=None,
        )
        repository = FakePlatformLedgerRepository()
        repository.environment_maximum_lifetime_seconds = 1800
        service = _request_handler(
            repository, ApprovedResourceCatalog((option,), targets=(available_local_target(),))
        )

        with self.assertRaises(HubApplicationError) as caught:
            await service.execute(
                RequestResourceCommand(
                    project_id=PROJECT_ID,
                    request=_command(ttl_seconds=3600),
                    idempotency_key="too-long-for-environment",
                )
            )

        self.assertEqual(caught.exception.code, "resource_lifetime_exceeded")
        self.assertFalse(any(call[0] == "add_resource" for call in repository.calls))

        repository = FakePlatformLedgerRepository()
        repository.environment_maximum_lifetime_seconds = 1800
        service = _request_handler(
            repository, ApprovedResourceCatalog((option,), targets=(available_local_target(),))
        )
        await service.execute(
            RequestResourceCommand(
                project_id=PROJECT_ID,
                request=_command(ttl_seconds=900),
                idempotency_key="within-environment-policy",
            )
        )
        accepted = next(call[1] for call in repository.calls if call[0] == "add_resource")
        self.assertEqual(accepted.lease.max_lifetime_seconds, 1800)

    async def test_vm_request_persists_the_approved_image_and_network_profile(self) -> None:
        target = InfrastructureTarget(
            id="aws-vm",
            name="AWS virtual machines",
            provider=InfrastructureProvider.AWS_EC2,
            capabilities=frozenset({TargetCapability.VIRTUAL_MACHINE}),
            available=True,
            configuration_reference="BACKEND_EC2_VM_*",
            capacity=Capacity(2, 4000, 4 * 1024**3, 64 * 1024**3),
        )
        option = VirtualMachineOption(
            version="al2023-2026.01",
            target_id=target.id,
            size=ResourceSize("t3.small", 2000, 2 * 1024**3, 32 * 1024**3),
            requestable=True,
            unavailable_reason=None,
            image_id="ami-0123456789abcdef0",
            image_owner_id="123456789012",
            network_profile_id="private",
        )
        repository = FakePlatformLedgerRepository()
        service = _request_handler(
            repository,
            ApprovedResourceCatalog(targets=(target,), virtual_machines=(option,)),
        )

        await service.execute(
            RequestResourceCommand(
                project_id=PROJECT_ID,
                request=_command(
                    template_id="virtual-machine",
                    version=option.version,
                    target_id=target.id,
                    size_id=option.size.id,
                ),
                idempotency_key="vm-request",
            )
        )

        resource = next(call[1] for call in repository.calls if call[0] == "add_resource")
        self.assertIsInstance(resource.specification, VirtualMachineSpecification)
        self.assertEqual(resource.specification.image_id, option.image_id)
        self.assertEqual(resource.specification.image_owner_id, option.image_owner_id)
        self.assertEqual(resource.specification.network_profile_id, option.network_profile_id)

    async def test_unconfigured_admission_quota_is_an_unavailable_application_error(self) -> None:
        class MissingTargetQuota(FakePlatformLedgerRepository):
            async def lock_admission(self, *, project_id, resource):
                facts = await super().lock_admission(project_id=project_id, resource=resource)
                return ResourceAdmission(
                    project_id=facts.project_id,
                    environment_id=facts.environment_id,
                    target_id=facts.target_id,
                    project_usage=facts.project_usage,
                    project_exists=facts.project_exists,
                    project_configured=facts.project_configured,
                    environment_exists=facts.environment_exists,
                    environment_maximum_lifetime_seconds=(
                        facts.environment_maximum_lifetime_seconds
                    ),
                    project_limit=facts.project_limit,
                    target_usage=facts.target_usage,
                    target_limit=None,
                    accepted_at=facts.accepted_at,
                )

        option = PostgresOption(
            version="16",
            size=ResourceSize("small", 250, 512, 1024),
            max_lifetime_seconds=7200,
            requestable=True,
            unavailable_reason=None,
        )
        repository = MissingTargetQuota()
        service = _request_handler(
            repository,
            ApprovedResourceCatalog((option,), targets=(available_local_target(),)),
        )

        with self.assertRaises(HubApplicationError) as error:
            await service.execute(
                RequestResourceCommand(
                    project_id=PROJECT_ID,
                    request=_command(),
                    idempotency_key="missing-quota",
                )
            )

        self.assertEqual(
            (error.exception.code, error.exception.kind), ("quota_unconfigured", "unavailable")
        )
        self.assertNotIn("add_resource", [call[0] for call in repository.calls])

    async def test_unsupported_version_is_422_without_acceptance(self) -> None:
        option = PostgresOption(requestable=True, unavailable_reason=None)
        repository = FakePlatformLedgerRepository()
        service = _request_handler(
            repository, ApprovedResourceCatalog((option,), targets=(available_local_target(),))
        )

        with self.assertRaises(HubApplicationError) as caught:
            await service.execute(
                RequestResourceCommand(
                    project_id=PROJECT_ID,
                    request=_command(version="99"),
                    idempotency_key="key-1",
                )
            )

        self.assertEqual(caught.exception.kind, "invalid")
        self.assertNotIn("add_resource", [call[0] for call in repository.calls])

    async def test_replay_returns_original_ids_before_disabled_catalog_check(self) -> None:
        original = ResourceOperation.provisioning_requested(
            operation_id=UUID(int=102),
            resource_id=UUID(int=101),
            generation=1,
            now=NOW,
        )
        repository = FakePlatformLedgerRepository()
        repository.replay = original
        service = _request_handler(repository, ApprovedResourceCatalog())

        result = await service.execute(
            RequestResourceCommand(
                project_id=PROJECT_ID,
                request=_command(),
                idempotency_key="key-1",
            )
        )

        self.assertEqual(
            result,
            AcceptedResourceRequest(
                resource_id=original.resource_id,
                operation_id=original.id,
                status=original.status,
            ),
        )
        self.assertEqual([call[0] for call in repository.calls], ["replay_request"])

    async def test_replay_is_rechecked_after_admission_locks_are_acquired(self) -> None:
        original = ResourceOperation.provisioning_requested(
            operation_id=UUID(int=202),
            resource_id=UUID(int=201),
            generation=1,
            now=NOW,
        )
        repository = FakePlatformLedgerRepository()
        repository.replay = original
        repository.replay_after_admission = True
        service = _request_handler(
            repository,
            ApprovedResourceCatalog(
                (
                    PostgresOption(
                        version="16",
                        size=ResourceSize("small", 250, 512, 1024),
                        max_lifetime_seconds=7200,
                        requestable=True,
                        unavailable_reason=None,
                    ),
                ),
                targets=(available_local_target(),),
            ),
        )

        result = await service.execute(
            RequestResourceCommand(
                project_id=PROJECT_ID,
                request=_command(),
                idempotency_key="key-1",
            )
        )

        self.assertEqual(result.resource_id, original.resource_id)
        self.assertEqual(result.operation_id, original.id)
        self.assertEqual(
            [call[0] for call in repository.calls],
            ["replay_request", "initialize_target_quota", "lock_admission", "replay_request"],
        )

    async def test_idempotency_conflict_propagates_without_acceptance(self) -> None:
        repository = FakePlatformLedgerRepository()
        repository.replay = ResourceOperation.provisioning_requested(
            operation_id=UUID(int=302),
            resource_id=UUID(int=301),
            generation=1,
            now=NOW,
        )
        repository.replay_hash_mismatch = True
        service = _request_handler(repository, ApprovedResourceCatalog())

        with self.assertRaises(HubApplicationError) as caught:
            await service.execute(
                RequestResourceCommand(
                    project_id=PROJECT_ID,
                    request=_command(),
                    idempotency_key="key-1",
                )
            )

        self.assertEqual(caught.exception.kind, "conflict")
        self.assertNotIn("add_resource", [call[0] for call in repository.calls])

    async def test_incomplete_persisted_idempotency_target_is_not_replayed(self) -> None:
        repository = FakePlatformLedgerRepository()
        repository.replay = ResourceOperation.provisioning_requested(
            operation_id=UUID(int=402),
            resource_id=UUID(int=401),
            generation=1,
            now=NOW,
        )
        repository.replay_operation_missing = True
        service = _request_handler(repository, ApprovedResourceCatalog())

        with self.assertRaises(HubApplicationError) as error:
            await service.execute(
                RequestResourceCommand(
                    project_id=PROJECT_ID,
                    request=_command(),
                    idempotency_key="key-1",
                )
            )

        self.assertEqual(error.exception.kind, "not_found")

    def test_resource_query_bounds_pagination(self) -> None:
        for invalid_limit in (False, True, 0, 101):
            with self.assertRaises(ValidationError):
                ListResourcesQuery(
                    project_id=PROJECT_ID,
                    after=None,
                    limit=invalid_limit,
                )

    async def test_project_and_resource_reads_hide_other_project_or_missing_records(self) -> None:
        repository = FakePlatformLedgerRepository()

        with self.assertRaises(HubApplicationError) as project_error:
            await GetProjectHandler(repository).execute(
                GetProjectQuery(project_id=OTHER_PROJECT_ID)
            )
        self.assertEqual(repository.calls, [("get_project", OTHER_PROJECT_ID)])
        with self.assertRaises(HubApplicationError):
            await GetProjectHandler(repository).execute(GetProjectQuery(project_id=PROJECT_ID))
        with self.assertRaises(HubApplicationError) as resource_error:
            await GetResourceHandler(repository).execute(GetResourceQuery(resource_id=RESOURCE_ID))
        with self.assertRaises(HubApplicationError) as operation_error:
            await GetOperationHandler(repository).execute(
                GetOperationQuery(operation_id=OPERATION_ID)
            )

        self.assertEqual(
            (
                project_error.exception.kind,
                resource_error.exception.kind,
                operation_error.exception.kind,
            ),
            ("not_found", "not_found", "not_found"),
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

        result = await ListResourcesHandler(repository).execute(
            ListResourcesQuery(
                project_id=PROJECT_ID,
                after=RESOURCE_ID,
                limit=100,
            )
        )

        self.assertEqual(result.items, ())
        self.assertEqual(repository.calls, [("list_resources", PROJECT_ID, RESOURCE_ID, 101, None)])


class CatalogApplicationTests(unittest.TestCase):
    def test_catalog_exposes_default_postgres_as_not_requestable(self) -> None:
        result = asyncio.run(
            ListCatalogHandler(ApprovedResourceCatalog()).execute(
                ListCatalogQuery(project_id=PROJECT_ID)
            )
        )

        self.assertEqual(result.project_id, PROJECT_ID)
        self.assertEqual(len(result.templates), 1)
        self.assertFalse(result.templates[0].requestable)
        self.assertEqual(result.templates[0].template_id, "postgres")

    def test_requestable_option_requires_a_configured_capable_target(self) -> None:
        with self.assertRaisesRegex(ValueError, "matching capable target"):
            ApprovedResourceCatalog((PostgresOption(requestable=True, unavailable_reason=None),))


if __name__ == "__main__":
    unittest.main()
