"""The HTTP platform host owns one Dishka ACTION scope per dispatch."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from dishka import AsyncContainer, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend import BackendContainer
from backend_settings import BackendSettings
from hub.application.interfaces.module import PlatformModule
from hub.application.interfaces.resources import ResourceRepository
from hub.application.resource_management.get_resource.query import GetResourceQuery
from hub.application.resource_management.read_models import ResourceDetails
from shared.authorization.credentials import RequestCredentials
from shared.authorization.interfaces import AuthorizationDecisionPort, RequestAuthenticator
from shared.authorization.models import AuthorizationDecision, TrustedIdentity
from shared.db.settings import DatabaseSettings


class _Session:
    def __init__(self) -> None:
        self.begins = 0
        self.commits = 0
        self.rollbacks = 0
        self.closes = 0

    async def begin(self) -> None:
        self.begins += 1

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1

    async def close(self) -> None:
        self.closes += 1

    async def scalar(self, _statement):
        return None


class _Authorizer:
    async def evaluate(self, _request):
        return AuthorizationDecision(True)


class _AuthorizerOverride(Provider):
    authorizer = provide(
        _Authorizer,
        provides=AuthorizationDecisionPort,
        scope=Scope.APP,
        override=True,
    )


class _IdentityOverride(Provider):
    @provide(scope=Scope.REQUEST, provides=RequestAuthenticator, override=True)
    def authenticator(self) -> RequestAuthenticator:
        class Authenticator:
            async def authenticate(self, _credentials):
                return TrustedIdentity(_TEST_ACTOR, _TEST_PROJECT, "developer", ("resources:read",))

        return Authenticator()

    @provide(scope=Scope.REQUEST, provides=RequestCredentials, override=True)
    def credentials(self) -> RequestCredentials:
        return RequestCredentials("token")


_TEST_ACTOR = uuid4()
_TEST_PROJECT = uuid4()


class _ResourceReads:
    def __init__(self, tracker: _ResourceReadTracker) -> None:
        self.tracker = tracker
        self.session: AsyncSession | None = None
        tracker.repositories.append(self)

    async def find_resource(self, project_id, resource_id) -> ResourceDetails:
        assert self.session is not None
        self.tracker.sessions_used.append(self.session)
        now = datetime.now(UTC)
        return ResourceDetails(
            id=resource_id,
            project_id=project_id,
            environment_id=None,
            owner_id=uuid4(),
            display_name="test-resource",
            template_id="postgres",
            target_id="local",
            size_id="small",
            desired_state="running",
            status="ready",
            revision=1,
            created_at=now,
            expires_at=now,
            failure_code=None,
        )


class _ResourceReadTracker:
    def __init__(self) -> None:
        self.repositories: list[_ResourceReads] = []
        self.sessions_used: list[AsyncSession] = []


class _SessionFactory:
    def __init__(self) -> None:
        self.sessions: list[_Session] = []

    def __call__(self) -> _Session:
        session = _Session()
        self.sessions.append(session)
        return session


class _SessionFactoryOverride(Provider):
    def __init__(self, sessions: _SessionFactory) -> None:
        super().__init__()
        self._sessions = sessions

    @provide(scope=Scope.APP, provides=async_sessionmaker[AsyncSession], override=True)
    def sessions(self) -> async_sessionmaker[AsyncSession]:
        return self._sessions  # type: ignore[return-value]


class _ActionOverrides(Provider):
    def __init__(self, reads: _ResourceReadTracker) -> None:
        super().__init__()
        self._reads = reads

    @provide(scope=Scope.ACTION, provides=ResourceRepository, override=True)
    def resources(self, session: AsyncSession) -> ResourceRepository:
        reads = _ResourceReads(self._reads)
        reads.session = session
        return reads  # type: ignore[return-value]


def _container(sessions: _SessionFactory, reads: _ResourceReadTracker) -> AsyncContainer:
    backend_settings = BackendSettings(token_pepper="test-token-pepper-" * 3)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost:1/devops_hub_test"
    )
    return BackendContainer(
        backend_settings,
        database_settings,
        overrides=(
            _SessionFactoryOverride(sessions),
            _ActionOverrides(reads),
            _AuthorizerOverride(),
            _IdentityOverride(),
        ),
    ).combined()


def test_platform_dispatch_uses_same_session_for_unit_and_repository(monkeypatch) -> None:
    trusted_project = _TEST_PROJECT
    membership_sessions = []

    async def project_roles(session, *_args, **_kwargs):
        membership_sessions.append(session)
        return {trusted_project: "developer"}

    monkeypatch.setattr(
        "hub.infra.module.project_roles_for_operation",
        project_roles,
    )

    async def ownership(_session, _message, _project_id, facts):
        from dataclasses import replace

        return replace(facts, owner_id=_TEST_ACTOR, target_exists=True)

    monkeypatch.setattr("hub.infra.module.trusted_ownership_facts", ownership)
    sessions = _SessionFactory()
    reads = _ResourceReadTracker()
    container = _container(sessions, reads)

    async def exercise() -> ResourceDetails:
        try:
            async with container() as request_container:
                host = await request_container.get(PlatformModule)
                result = await host.query(
                    GetResourceQuery(project_id=trusted_project, resource_id=uuid4())
                )
                assert result.is_ok
                return result.value
        finally:
            await container.close()

    result = asyncio.run(exercise())
    assert result.project_id == trusted_project
    assert len(sessions.sessions) == 1
    assert membership_sessions == reads.sessions_used == [sessions.sessions[0]]
    assert len(reads.repositories) == 1
    assert reads.repositories[0].session is sessions.sessions[0]
    session = sessions.sessions[0]
    assert session.begins == session.commits == session.closes == 1
    assert session.rollbacks == 0


def test_platform_dispatch_creates_a_fresh_action_unit_for_each_call(monkeypatch) -> None:
    trusted_project = _TEST_PROJECT
    membership_sessions = []

    async def project_roles(session, *_args, **_kwargs):
        membership_sessions.append(session)
        return {trusted_project: "developer"}

    monkeypatch.setattr(
        "hub.infra.module.project_roles_for_operation",
        project_roles,
    )

    async def ownership(_session, _message, _project_id, facts):
        from dataclasses import replace

        return replace(facts, owner_id=_TEST_ACTOR, target_exists=True)

    monkeypatch.setattr("hub.infra.module.trusted_ownership_facts", ownership)
    sessions = _SessionFactory()
    reads = _ResourceReadTracker()
    container = _container(sessions, reads)

    async def exercise() -> tuple[ResourceDetails, ResourceDetails]:
        try:
            async with container() as request_container:
                host = await request_container.get(PlatformModule)
                first = await host.query(
                    GetResourceQuery(project_id=trusted_project, resource_id=uuid4())
                )
                second = await host.query(
                    GetResourceQuery(project_id=trusted_project, resource_id=uuid4())
                )
                assert first.is_ok
                assert second.is_ok
                return first.value, second.value
        finally:
            await container.close()

    first, second = asyncio.run(exercise())
    assert first.id != second.id
    assert len(sessions.sessions) == 2
    assert sessions.sessions[0] is not sessions.sessions[1]
    assert membership_sessions == reads.sessions_used == sessions.sessions
    assert len(reads.repositories) == 2
    assert reads.repositories[0] is not reads.repositories[1]
    assert [repository.session for repository in reads.repositories] == sessions.sessions
    assert all(
        session.begins == session.commits == session.closes == 1 for session in sessions.sessions
    )
