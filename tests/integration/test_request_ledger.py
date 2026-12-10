"""PostgreSQL integration checks for atomic request acceptance and project scoping."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from test_foundation_postgres import async_engine_for

from hub.application.projects.create_project.command import (
    CreateProjectCommand,
)
from hub.application.resources.catalog.models import (
    PostgresOption,
    ResourceSize,
)
from hub.application.resources.idempotency import IdempotencyKey
from hub.application.resources.request_database.command import (  # noqa: E501
    DatabaseRequest,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from hub.domain.projects.environment import Environment, EnvironmentName
from hub.domain.projects.project import Project, ProjectName, TeamName
from hub.domain.resources.capacity import Capacity, ResourceAdmission
from hub.domain.resources.operation import ResourceOperation
from hub.domain.resources.resource import Resource, ResourceName
from hub.domain.resources.specification import ResourceSpecification
from hub.infra.persistence.models.project_access import ProjectRow, TeamRow
from hub.infra.persistence.models.resources import (
    IdempotencyRecord,
    Operation,
    QuotaBudget,
    Reservation,
)
from hub.infra.persistence.models.resources import (
    Resource as ResourceRow,
)
from hub.infra.persistence.repositories.projects import (
    SQLAlchemyProjectRepository,
)
from hub.infra.persistence.repositories.resource import (
    SQLAlchemyResourceRepository,
)
from identity.infra.persistence.models.user import UserRow
from shared.outbox.model import OutboxMessage

pytestmark = pytest.mark.postgres


def seed_identity(engine, *, user_id=None, project_id=None, team_id=None, project_name="demo"):
    user_id, project_id, team_id = user_id or uuid4(), project_id or uuid4(), team_id or uuid4()
    with Session(engine) as session, session.begin():
        session.add_all(
            [
                UserRow(id=user_id, username=f"user-{user_id}"),
                ProjectRow(id=project_id, name=project_name),
                TeamRow(id=team_id, name=f"team-{team_id}"),
            ]
        )
    return user_id, project_id, team_id


def access(user_id, project_id):
    return {"actor_id": user_id, "project_id": project_id}


def command_for(project_id, environment_id, *, display_name="test-db"):
    return DatabaseRequest(environment_id, display_name, "postgres", "16", "local", "small", 3600)


def option(*, cpu=500, memory=512 * 1024 * 1024, storage=1024 * 1024 * 1024):
    return PostgresOption(
        requestable=True,
        unavailable_reason=None,
        size=ResourceSize("small", cpu, memory, storage),
    )


async def register(database, command, project_id, team_id):
    async with AsyncSession(database) as session, session.begin():
        registration = Project(
            id=project_id,
            name=ProjectName(command.name),
            owning_team_id=team_id,
            owning_team_name=TeamName(command.owning_team),
            environments=tuple(
                Environment(uuid4(), project_id, EnvironmentName(name))
                for name in command.environments
            ),
            configured=True,
        )
        projects = SQLAlchemyProjectRepository(session)
        await projects.add(registration)
        await SQLAlchemyResourceRepository(session).initialize_project_quota(
            project_id, Capacity(3, 2000, 2147483648, 5368709120)
        )
        return await projects.get_project(project_id)


async def request(
    database, user_id, project_id, environment_id, *, key="same-key", digest="a" * 64
):
    now = datetime.now(UTC)
    selected = option()
    request = command_for(project_id, environment_id)
    lifecycle = Resource.request(
        resource_id=uuid4(),
        project_id=project_id,
        environment_id=environment_id,
        owner_id=user_id,
        installation_id=uuid4(),
        name=ResourceName(request.display_name),
        specification=ResourceSpecification(
            request.template_id,
            request.version,
            request.target_id,
            selected.size.id,
            selected.size.cpu_millis,
            selected.size.memory_bytes,
            selected.size.storage_bytes,
            selected.size.storage_enforcement,
        ),
        now=now,
        ttl_seconds=request.ttl_seconds,
        max_lifetime_seconds=selected.max_lifetime_seconds,
    )
    async with AsyncSession(database) as session, session.begin():
        return await accept_lifecycle(
            SQLAlchemyResourceRepository(session),
            user_id,
            project_id,
            lifecycle,
            IdempotencyKey(key),
            digest,
        )


def lifecycle_for(user_id, project_id, environment_id, now, ttl_seconds=3600):
    selected = option()
    request = command_for(project_id, environment_id)
    return Resource.request(
        resource_id=uuid4(),
        project_id=project_id,
        environment_id=environment_id,
        owner_id=user_id,
        installation_id=uuid4(),
        name=ResourceName(request.display_name),
        specification=ResourceSpecification(
            request.template_id,
            request.version,
            request.target_id,
            selected.size.id,
            selected.size.cpu_millis,
            selected.size.memory_bytes,
            selected.size.storage_bytes,
            selected.size.storage_enforcement,
        ),
        now=now,
        ttl_seconds=ttl_seconds,
        max_lifetime_seconds=selected.max_lifetime_seconds,
    )


async def accept_lifecycle(repository, user_id, project_id, lifecycle, key, digest):
    admission = await repository.lock_admission(
        project_id=project_id,
        actor_id=user_id,
        resource=lifecycle,
        key=key,
        request_hash=digest,
    )
    if not isinstance(admission, ResourceAdmission):
        return admission
    admission.require_matches(lifecycle)
    requested = Capacity(
        1,
        lifecycle.specification.cpu_millis,
        lifecycle.specification.memory_bytes,
        lifecycle.specification.storage_bytes,
    )
    try:
        admission.require_available(requested)
    except DomainError as error:
        raise PlatformRequestError(
            "quota_exceeded", "Resource request exceeds configured capacity", 409
        ) from error
    accepted_lifecycle = lifecycle.accepted_at(admission.accepted_at)
    operation = ResourceOperation.provisioning_requested(
        operation_id=uuid4(),
        resource_id=accepted_lifecycle.id,
        generation=accepted_lifecycle.generation,
        now=admission.accepted_at,
    )
    return await repository.accept_database_request(
        actor_id=user_id,
        resource=accepted_lifecycle,
        operation=operation,
        key=key,
        request_hash=digest,
    )


def test_registration_is_idempotent_configurable_and_creates_only_project_quota(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    database = async_engine_for(postgres_engine)
    registration = CreateProjectCommand(
        name="demo", owning_team="platform", environments=("dev", "test")
    )
    try:
        first = asyncio.run(register(database, registration, project_id, team_id))
        second = asyncio.run(register(database, registration, project_id, team_id))
        assert first == second
        assert [environment.name for environment in first.environments] == ["dev", "test"]
        with pytest.raises(PlatformRequestError) as conflict:
            asyncio.run(
                register(
                    database,
                    CreateProjectCommand(
                        name="demo",
                        owning_team="platform",
                        environments=("dev",),
                    ),
                    project_id,
                    team_id,
                )
            )
        assert conflict.value.status == 409
        with Session(postgres_engine) as session:
            budget = session.get(QuotaBudget, ("project", str(project_id)))
            assert (budget.max_resources, budget.max_cpu_millis) == (3, 2000)
            assert session.get(QuotaBudget, ("target", "local")) is None
    finally:
        asyncio.run(database.dispose())


def test_project_can_be_configured_once(postgres_engine):
    _user_id, project_id, team_id = seed_identity(postgres_engine)
    with Session(postgres_engine) as session, session.begin():
        session.add(
            ProjectRow(
                id=project_id,
                name="demo",
                owning_team_id=None,
                owning_team_name=None,
                configured=False,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        result = asyncio.run(
            register(
                database,
                CreateProjectCommand(
                    name="demo",
                    owning_team="platform",
                    environments=("dev",),
                ),
                project_id,
                team_id,
            )
        )
        assert result.configured
    finally:
        asyncio.run(database.dispose())


def test_project_update_preserves_environment_ids_and_does_not_upsert(postgres_engine):
    project_id, team_id = uuid4(), uuid4()
    database = async_engine_for(postgres_engine)

    async def update_project() -> None:
        try:
            async with AsyncSession(database) as session, session.begin():
                session.add(TeamRow(id=team_id, name=f"team-{team_id}"))
                await session.flush()
                repository = SQLAlchemyProjectRepository(session)
                original = Project.register(
                    project_id=project_id,
                    name=ProjectName("before"),
                    owning_team_id=team_id,
                    owning_team_name=TeamName("platform"),
                    environment_names=(EnvironmentName("dev"), EnvironmentName("prod")),
                    environment_ids=(uuid4(), uuid4()),
                )
                await repository.add(original)
            async with AsyncSession(database) as session, session.begin():
                repository = SQLAlchemyProjectRepository(session)
                loaded = await repository.get(project_id)
                assert loaded is not None
                assert await repository.save(loaded.rename(ProjectName("after")))
                updated = await repository.get(project_id)
                assert updated is not None
                assert updated.name.value == "after"
                assert updated.environments == loaded.environments
                missing = Project.register(
                    project_id=uuid4(),
                    name=ProjectName("missing"),
                    owning_team_id=team_id,
                    owning_team_name=TeamName("platform"),
                    environment_names=(EnvironmentName("dev"),),
                    environment_ids=(uuid4(),),
                )
                assert not await repository.save(missing)
        finally:
            await database.dispose()

    asyncio.run(update_project())


def test_duplicate_requests_replay_and_concurrent_duplicates_allocate_once(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    with Session(postgres_engine) as session, session.begin():
        session.add(
            QuotaBudget(
                scope="target",
                scope_id="local",
                max_resources=10,
                max_cpu_millis=10000,
                max_memory_bytes=2**40,
                max_storage_bytes=2**40,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        registration = asyncio.run(
            register(
                database,
                CreateProjectCommand(
                    name="demo",
                    owning_team="platform",
                    environments=("dev",),
                ),
                project_id,
                team_id,
            )
        )
        environment_id = registration.environments[0].id

        async def concurrent():
            return await asyncio.gather(
                request(database, user_id, project_id, environment_id),
                request(database, user_id, project_id, environment_id),
            )

        first, second = asyncio.run(concurrent())
        assert first == second
        with Session(postgres_engine) as session:
            assert session.scalar(select(func.count()).select_from(ResourceRow)) == 1
            assert session.scalar(select(func.count()).select_from(Operation)) == 1
            assert session.scalar(select(func.count()).select_from(Reservation)) == 1
            assert session.scalar(select(func.count()).select_from(IdempotencyRecord)) == 1
            outbox_message = session.scalar(select(OutboxMessage))
            assert outbox_message is not None
            assert outbox_message.topic == "devops_platform.resources.process_operation"
            assert outbox_message.payload == {"operation_id": str(first.operation_id)}
        with pytest.raises(PlatformRequestError) as conflict:
            asyncio.run(request(database, user_id, project_id, environment_id, digest="b" * 64))
        assert conflict.value.code == "idempotency_conflict"

        async def replay_after_acceptance():
            async with AsyncSession(database) as session:
                repository = SQLAlchemyResourceRepository(session)
                return await repository.replay_request(
                    access(user_id, project_id), IdempotencyKey("same-key"), "a" * 64
                )

        assert asyncio.run(replay_after_acceptance()) == first
    finally:
        asyncio.run(database.dispose())


def test_quota_boundary_counts_unreleased_reservations_and_scopes_reads(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    _other_user, other_project_id, other_team_id = seed_identity(
        postgres_engine, project_name="other"
    )
    with Session(postgres_engine) as session, session.begin():
        for project in (project_id, other_project_id):
            session.add(
                QuotaBudget(
                    scope="project",
                    scope_id=str(project),
                    max_resources=1,
                    max_cpu_millis=500,
                    max_memory_bytes=512 * 1024 * 1024,
                    max_storage_bytes=2**30,
                )
            )
        session.add(
            QuotaBudget(
                scope="target",
                scope_id="local",
                max_resources=1,
                max_cpu_millis=10000,
                max_memory_bytes=2**40,
                max_storage_bytes=2**40,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        registrations = [
            asyncio.run(
                register(
                    database,
                    CreateProjectCommand(
                        name=name,
                        owning_team="platform",
                        environments=("dev",),
                    ),
                    project,
                    team,
                )
            )
            for name, project, team in (
                ("demo", project_id, team_id),
                ("other", other_project_id, other_team_id),
            )
        ]
        accepted = asyncio.run(
            request(database, user_id, project_id, registrations[0].environments[0].id)
        )
        with pytest.raises(PlatformRequestError) as over:
            asyncio.run(
                request(
                    database,
                    user_id,
                    project_id,
                    registrations[0].environments[0].id,
                    key="second",
                )
            )
        assert over.value.code == "quota_exceeded"
        with pytest.raises(PlatformRequestError) as target_over:
            asyncio.run(
                request(
                    database,
                    user_id,
                    other_project_id,
                    registrations[1].environments[0].id,
                    key="other-project",
                )
            )
        assert target_over.value.code == "quota_exceeded"

        async def assert_project_scoping():
            async with AsyncSession(database) as session:
                repository = SQLAlchemyResourceRepository(session)
                resource = await repository.find_resource(accepted.resource_id)
                operation = await repository.find_operation(accepted.operation_id)
                assert resource is not None and resource.project_id == project_id
                assert operation is not None and operation.resource_id == accepted.resource_id
                assert await repository.list_resources(other_project_id, None, 20) == ()

        asyncio.run(assert_project_scoping())
    finally:
        asyncio.run(database.dispose())


def test_concurrent_distinct_keys_respect_project_quota(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    with Session(postgres_engine) as session, session.begin():
        session.add(
            QuotaBudget(
                scope="target",
                scope_id="local",
                max_resources=10,
                max_cpu_millis=10000,
                max_memory_bytes=2**40,
                max_storage_bytes=2**40,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        registration = asyncio.run(
            register(
                database,
                CreateProjectCommand(
                    name="demo",
                    owning_team="platform",
                    environments=("dev",),
                ),
                project_id,
                team_id,
            )
        )
        with Session(postgres_engine) as session, session.begin():
            budget = session.get(QuotaBudget, ("project", str(project_id)))
            budget.max_resources = 1

        async def concurrent():
            return await asyncio.gather(
                request(
                    database,
                    user_id,
                    project_id,
                    registration.environments[0].id,
                    key="project-capacity-a",
                    digest="a" * 64,
                ),
                request(
                    database,
                    user_id,
                    project_id,
                    registration.environments[0].id,
                    key="project-capacity-b",
                    digest="b" * 64,
                ),
                return_exceptions=True,
            )

        outcomes = asyncio.run(concurrent())
        accepted = [result for result in outcomes if not isinstance(result, Exception)]
        rejected = [result for result in outcomes if isinstance(result, PlatformRequestError)]
        assert len(accepted) == len(rejected) == 1
        assert rejected[0].code == "quota_exceeded"
        with Session(postgres_engine) as session:
            for model in (ResourceRow, Operation, Reservation):
                assert session.scalar(select(func.count()).select_from(model)) == 1
    finally:
        asyncio.run(database.dispose())


def test_concurrent_projects_respect_shared_target_quota(postgres_engine):
    first_user, first_project, first_team = seed_identity(postgres_engine)
    second_user, second_project, second_team = seed_identity(postgres_engine, project_name="other")
    with Session(postgres_engine) as session, session.begin():
        session.add(
            QuotaBudget(
                scope="target",
                scope_id="local",
                max_resources=1,
                max_cpu_millis=10000,
                max_memory_bytes=2**40,
                max_storage_bytes=2**40,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        registrations = [
            asyncio.run(
                register(
                    database,
                    CreateProjectCommand(
                        name=name,
                        owning_team="platform",
                        environments=("dev",),
                    ),
                    project,
                    team,
                )
            )
            for name, project, team in (
                ("demo", first_project, first_team),
                ("other", second_project, second_team),
            )
        ]

        async def concurrent():
            return await asyncio.gather(
                request(
                    database,
                    first_user,
                    first_project,
                    registrations[0].environments[0].id,
                    key="target-capacity-a",
                    digest="a" * 64,
                ),
                request(
                    database,
                    second_user,
                    second_project,
                    registrations[1].environments[0].id,
                    key="target-capacity-b",
                    digest="b" * 64,
                ),
                return_exceptions=True,
            )

        outcomes = asyncio.run(concurrent())
        accepted = [result for result in outcomes if not isinstance(result, Exception)]
        rejected = [result for result in outcomes if isinstance(result, PlatformRequestError)]
        assert len(accepted) == len(rejected) == 1
        assert rejected[0].code == "quota_exceeded"
        with Session(postgres_engine) as session:
            for model in (ResourceRow, Operation, Reservation):
                assert session.scalar(select(func.count()).select_from(model)) == 1
    finally:
        asyncio.run(database.dispose())


def test_lease_starts_after_quota_lock_wait(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    with Session(postgres_engine) as session, session.begin():
        session.add(
            QuotaBudget(
                scope="target",
                scope_id="local",
                max_resources=10,
                max_cpu_millis=10000,
                max_memory_bytes=2**40,
                max_storage_bytes=2**40,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        registration = asyncio.run(
            register(
                database,
                CreateProjectCommand(
                    name="demo",
                    owning_team="platform",
                    environments=("dev",),
                ),
                project_id,
                team_id,
            )
        )
        environment_id = registration.environments[0].id
        app_name = "ledger-lease-lock-test"

        async def submit_after_lock_wait():
            async with AsyncSession(database) as lock_holder:
                async with lock_holder.begin():
                    accepted_at = await lock_holder.scalar(select(func.clock_timestamp()))
                    assert accepted_at is not None
                    old_expiry = accepted_at + timedelta(seconds=1)
                    for scope, scope_id in sorted(
                        (("project", str(project_id)), ("target", "local"))
                    ):
                        await lock_holder.scalar(
                            select(QuotaBudget)
                            .where(
                                QuotaBudget.scope == scope,
                                QuotaBudget.scope_id == scope_id,
                            )
                            .with_for_update()
                        )

                    async def accept_blocked_request():
                        async with (
                            AsyncSession(database) as request_session,
                            request_session.begin(),
                        ):
                            await request_session.execute(
                                text(f"SET application_name = '{app_name}'")
                            )
                            return await accept_lifecycle(
                                SQLAlchemyResourceRepository(request_session),
                                user_id,
                                project_id,
                                lifecycle_for(user_id, project_id, environment_id, accepted_at, 1),
                                IdempotencyKey("lease-after-lock"),
                                "e" * 64,
                            )

                    request_task = asyncio.create_task(accept_blocked_request())
                    try:
                        async with asyncio.timeout(5):
                            while True:
                                await lock_holder.execute(text("SELECT pg_stat_clear_snapshot()"))
                                waiting = await lock_holder.scalar(
                                    text(
                                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                                        "WHERE application_name = :app_name "
                                        "AND wait_event_type = 'Lock')"
                                    ),
                                    {"app_name": app_name},
                                )
                                if waiting:
                                    break
                                await asyncio.sleep(0.01)
                            while (
                                await lock_holder.scalar(select(func.clock_timestamp()))
                                < old_expiry
                            ):
                                await asyncio.sleep(0.01)
                    except BaseException:
                        request_task.cancel()
                        await asyncio.gather(request_task, return_exceptions=True)
                        raise
                return await request_task, old_expiry

        accepted, previous_expiry = asyncio.run(submit_after_lock_wait())
        with Session(postgres_engine) as session:
            resource = session.get(ResourceRow, accepted.resource_id)
            assert resource.created_at >= previous_expiry
            assert resource.expires_at - resource.created_at == timedelta(seconds=1)
    finally:
        asyncio.run(database.dispose())


def test_acceptance_rolls_back_all_ledger_rows_with_outer_transaction(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    with Session(postgres_engine) as session, session.begin():
        session.add(
            QuotaBudget(
                scope="target",
                scope_id="local",
                max_resources=10,
                max_cpu_millis=10000,
                max_memory_bytes=2**40,
                max_storage_bytes=2**40,
            )
        )
    database = async_engine_for(postgres_engine)
    try:
        registration = asyncio.run(
            register(
                database,
                CreateProjectCommand(
                    name="demo",
                    owning_team="platform",
                    environments=("dev",),
                ),
                project_id,
                team_id,
            )
        )

        async def rolled_back():
            async with AsyncSession(database) as session:
                async with session.begin():
                    await accept_lifecycle(
                        SQLAlchemyResourceRepository(session),
                        user_id,
                        project_id,
                        lifecycle_for(
                            user_id,
                            project_id,
                            registration.environments[0].id,
                            datetime.now(UTC),
                        ),
                        IdempotencyKey("rolled-back"),
                        "c" * 64,
                    )
                    raise RuntimeError("force caller rollback")

        with pytest.raises(RuntimeError):
            asyncio.run(rolled_back())
        with Session(postgres_engine) as session:
            for model in (
                ResourceRow,
                Operation,
                Reservation,
                IdempotencyRecord,
                OutboxMessage,
            ):
                assert session.scalar(select(func.count()).select_from(model)) == 0
    finally:
        asyncio.run(database.dispose())


def test_request_requires_registered_environment_and_target_quota(postgres_engine):
    user_id, project_id, team_id = seed_identity(postgres_engine)
    database = async_engine_for(postgres_engine)
    try:
        registration = asyncio.run(
            register(
                database,
                CreateProjectCommand(
                    name="demo",
                    owning_team="platform",
                    environments=("dev",),
                ),
                project_id,
                team_id,
            )
        )
        now = datetime.now(UTC)
        with pytest.raises(PlatformRequestError) as missing_target:
            asyncio.run(request(database, user_id, project_id, registration.environments[0].id))
        assert missing_target.value.code == "quota_unconfigured"
        with Session(postgres_engine) as session, session.begin():
            session.add(
                QuotaBudget(
                    scope="target",
                    scope_id="local",
                    max_resources=10,
                    max_cpu_millis=10000,
                    max_memory_bytes=2**40,
                    max_storage_bytes=2**40,
                )
            )
        with pytest.raises(PlatformRequestError) as wrong_environment:

            async def invalid_environment():
                async with AsyncSession(database) as session, session.begin():
                    await accept_lifecycle(
                        SQLAlchemyResourceRepository(session),
                        user_id,
                        project_id,
                        lifecycle_for(user_id, project_id, uuid4(), now),
                        IdempotencyKey("invalid-env"),
                        "d" * 64,
                    )

            asyncio.run(invalid_environment())
        assert wrong_environment.value.status == 404
    finally:
        asyncio.run(database.dispose())
