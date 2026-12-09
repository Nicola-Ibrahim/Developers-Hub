import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from dishka import Provider, Scope, make_async_container, provide
from handler_registries import IDENTITY_HANDLERS
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.composition import (
    IdentityPlatformIntegrationProvider,
)
from backend_settings import BackendSettings
from identity.application.authentication.authenticate_session.handler import (
    AuthenticateSessionHandler,
)
from identity.application.authentication.logout import handler as logout_module
from identity.application.authentication.logout.command import LogoutCommand
from identity.application.authentication.logout.handler import LogoutHandler
from identity.application.sessions.list_sessions.handler import ListSessionsHandler
from identity.application.sessions.revoke_all_sessions import handler as revoke_all_sessions_module
from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.application.sessions.revoke_all_sessions.handler import RevokeAllSessionsHandler
from identity.application.sessions.revoke_session import handler as revoke_session_module
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.application.sessions.revoke_session.handler import RevokeSessionHandler
from identity.application.sessions.rotate_csrf.handler import RotateCsrfHandler
from identity.application.sessions.select_active_project.handler import SelectActiveProjectHandler
from identity.domain.aggregates.session import Session
from identity.domain.value_objects.session_expiry import SessionExpiry
from identity.module import IdentityModule
from shared.authorization.credentials import RequestCredentials
from shared.db.unit_of_work import SqlAlchemyUnitOfWork


def test_session_revocation_is_idempotent_and_keeps_first_timestamp() -> None:
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    revoked_at = created_at + timedelta(minutes=1)
    session = Session(
        uuid4(),
        uuid4(),
        created_at,
        created_at,
        SessionExpiry.from_login(created_at),
        None,
        1,
    )

    revoked = session.revoke(revoked_at)

    assert revoked.revoked_at == revoked_at
    assert revoked.revoke(revoked_at + timedelta(minutes=1)) is revoked


def test_revoke_handler_authorizes_and_persists_for_dispatch_transaction(monkeypatch) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    user_id, session_id = uuid4(), uuid4()
    session = Session(
        session_id,
        user_id,
        now,
        now,
        SessionExpiry.from_login(now),
        None,
        1,
    )

    class Authorization:
        async def load_for_revocation(self, owner_id, target_id):
            assert (owner_id, target_id) == (user_id, session_id)
            return session

        async def save(self, revoked):
            self.saved = revoked

    repository = Authorization()

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return now

    monkeypatch.setattr(revoke_session_module, "datetime", FixedDateTime)
    handler = RevokeSessionHandler(repository)

    assert asyncio.run(
        handler.execute(RevokeSessionCommand(actor_id=user_id, session_id=session_id))
    )
    assert repository.saved.revoked_at == now


def test_logout_and_revoke_all_write_using_prevalidated_session_context(monkeypatch) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    user_id = uuid4()
    session = Session(uuid4(), user_id, now, now, SessionExpiry.from_login(now), None, 1)
    calls: list[tuple[str, object]] = []

    class Authorization:
        async def load_for_revocation(self, owner_id, target_id):
            calls.append(("logout", (owner_id, target_id)))
            return session

        async def save(self, revoked):
            calls.append(("save", revoked.revoked_at))

        async def logout_all(self, owner_id, time):
            calls.append(("logout_all", (owner_id, time)))
            return 3

    repository = Authorization()

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return now

    monkeypatch.setattr(logout_module, "datetime", FixedDateTime)
    monkeypatch.setattr(revoke_all_sessions_module, "datetime", FixedDateTime)

    logout = LogoutHandler(repository)
    revoke_all = RevokeAllSessionsHandler(repository)

    async def verify() -> None:
        assert (
            await logout.execute(
                LogoutCommand(actor_id=user_id, authenticated_session_id=session.id)
            )
        ).revoked
        assert (await revoke_all.execute(RevokeAllSessionsCommand(actor_id=user_id))).count == 3

    asyncio.run(verify())
    assert calls == [
        ("logout", (user_id, session.id)),
        ("save", now),
        ("logout_all", (user_id, now)),
    ]


def test_action_handlers_get_fresh_sessions_and_share_each_uow_session() -> None:
    created_sessions = []

    class FakeSession:
        async def close(self):
            return None

    class SessionFactory:
        def __call__(self):
            session = FakeSession()
            created_sessions.append(session)
            return session

    session_factory = SessionFactory()
    backend_settings = BackendSettings(token_pepper="t" * 40)

    class RootProvider(Provider):
        @provide(scope=Scope.APP)
        def sessions(self) -> async_sessionmaker[AsyncSession]:
            return session_factory

        @provide(scope=Scope.APP)
        def backend_settings(self) -> BackendSettings:
            return backend_settings

        @provide(scope=Scope.REQUEST)
        def request_credentials(self) -> RequestCredentials:
            return RequestCredentials()

        @provide(scope=Scope.ACTION)
        def action_session(self, sessions: async_sessionmaker[AsyncSession]) -> AsyncSession:
            return sessions()

        unit = provide(SqlAlchemyUnitOfWork, scope=Scope.ACTION)

    async def verify() -> None:
        container = make_async_container(
            RootProvider(),
            IdentityModule(IDENTITY_HANDLERS),
            IdentityPlatformIntegrationProvider(),
            context={},
        )
        try:
            for handler_type in (
                LogoutHandler,
                RevokeAllSessionsHandler,
                RevokeSessionHandler,
                AuthenticateSessionHandler,
                ListSessionsHandler,
                RotateCsrfHandler,
                SelectActiveProjectHandler,
            ):
                async with container(scope=Scope.ACTION) as action:
                    handler = await action.get(handler_type)
                    session = created_sessions[-1]
                    unit = await action.get(SqlAlchemyUnitOfWork)
                    if handler_type in (
                        LogoutHandler,
                        RevokeAllSessionsHandler,
                        RevokeSessionHandler,
                    ):
                        assert handler.sessions._session is session
                    else:
                        assert handler.repository._session is session
                    assert unit.session is session
            assert len(created_sessions) == 7
            assert len({id(session) for session in created_sessions}) == 7
        finally:
            await container.close()

    asyncio.run(verify())
