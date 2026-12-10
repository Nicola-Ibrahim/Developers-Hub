"""Session state transitions remain idempotent and handlers use trusted principal facts."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from identity.application.authentication.logout.command import LogoutCommand
from identity.application.authentication.logout.handler import LogoutHandler
from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.application.sessions.revoke_all_sessions.handler import RevokeAllSessionsHandler
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.application.sessions.revoke_session.handler import RevokeSessionHandler
from identity.contracts import AuthenticatedPrincipal
from identity.domain.aggregates.session import Session
from identity.domain.value_objects.session_expiry import SessionExpiry


def test_session_revocation_is_idempotent_and_keeps_first_timestamp() -> None:
    created_at = datetime(2026, 1, 1, tzinfo=UTC)
    revoked_at = created_at + timedelta(minutes=1)
    user_id = uuid4()
    session = Session(
        uuid4(), user_id, 1, created_at, created_at, SessionExpiry.from_login(created_at), None
    )
    revoked = session.revoke(revoked_at)
    assert revoked.revoked_at == revoked_at
    assert revoked.revoke(revoked_at + timedelta(minutes=1)) is revoked


def test_session_commands_have_no_actor_or_session_context_fields() -> None:
    assert set(LogoutCommand.model_fields) == set()
    assert set(RevokeAllSessionsCommand.model_fields) == set()
    assert set(RevokeSessionCommand.model_fields) == {"session_id"}


def test_revoke_and_logout_handlers_use_authenticated_principal(monkeypatch) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    user_id, session_id = uuid4(), uuid4()
    principal = AuthenticatedPrincipal(user_id, session_id)
    session = Session(session_id, user_id, 1, now, now, SessionExpiry.from_login(now), None)

    class Repository:
        async def get_for_update(self, owner_id, target_id):
            assert owner_id == user_id
            self.target_id = target_id
            return session

        async def save(self, updated):
            self.updated = updated

        async def revoke_all(self, owner_id, at):
            assert owner_id == user_id
            assert at == now
            return 3

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return now

    monkeypatch.setattr(
        "identity.application.sessions.revoke_session.handler.datetime", FixedDateTime
    )
    monkeypatch.setattr(
        "identity.application.authentication.logout.handler.datetime", FixedDateTime
    )
    monkeypatch.setattr(
        "identity.application.sessions.revoke_all_sessions.handler.datetime", FixedDateTime
    )
    repository = Repository()
    asyncio.run(
        RevokeSessionHandler(repository, principal).execute(
            RevokeSessionCommand(session_id=session_id)
        )
    )
    assert repository.target_id == session_id
    assert repository.updated.revoked_at == now
    asyncio.run(LogoutHandler(repository, principal).execute(LogoutCommand()))
    assert repository.target_id == session_id
    assert repository.updated.revoked_at == now
    assert (
        asyncio.run(
            RevokeAllSessionsHandler(repository, principal).execute(RevokeAllSessionsCommand())
        )
        == 3
    )
