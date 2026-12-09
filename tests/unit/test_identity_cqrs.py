import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from hub.application.projects.list_project_members.handler import (
    ListProjectMembersHandler,
)
from hub.application.projects.list_project_members.query import (
    ListProjectMembersQuery,
)
from hub.application.projects.manage_project_membership.command import (
    ManageProjectMembershipCommand,
)
from hub.application.projects.manage_project_membership.handler import (
    ManageProjectMembershipHandler,
)
from hub.domain.errors import InvalidProjectRole
from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.accounts.create_user.handler import CreateUserHandler
from identity.application.authentication.authenticate_session import (
    handler as authenticate_session_module,
)
from identity.application.authentication.authenticate_session.handler import (
    AuthenticateSessionHandler,
)
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.domain.aggregates.session import Session
from identity.domain.records import (
    AccountSessionDetails,
    SessionAuthenticationState,
    SessionPrincipal,
)
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.domain.value_objects.session_expiry import SessionExpiry

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class Passwords:
    def hash(self, password: str) -> str:
        return f"encoded:{password}"

    def verify(self, password: str, encoded: str) -> bool:
        return encoded == f"encoded:{password}"


def test_create_internal_user_handler_builds_normalized_domain_name() -> None:
    class Repository:
        async def create_user(self, user, password_hash, now):
            self.values = (user.user_name.value, password_hash, now)
            return uuid4()

    repository = Repository()
    asyncio.run(
        CreateUserHandler(repository, Passwords()).execute(
            CreateUserCommand(user_name=" Developer ", password="long-enough-password")
        )
    )

    assert repository.values[:2] == ("developer", "encoded:long-enough-password")


def test_membership_command_validates_project_role_before_persistence() -> None:
    class Repository:
        async def set_membership(self, **values):
            raise AssertionError(f"unexpected persistence call: {values}")

    actor_id, project_id = uuid4(), uuid4()
    with pytest.raises(InvalidProjectRole, match="role"):
        asyncio.run(
            ManageProjectMembershipHandler(Repository()).execute(
                ManageProjectMembershipCommand(
                    actor_id=actor_id,
                    project_id=project_id,
                    user_id=uuid4(),
                    role="owner",
                    now=NOW,
                )
            )
        )


def test_project_member_query_is_read_only_and_project_scoped() -> None:
    actor_id, project_id = uuid4(), uuid4()

    class ReadRepository:
        async def list_project_members(self, *, project_id):
            self.project_id = project_id
            return ()

    repository = ReadRepository()
    result = asyncio.run(
        ListProjectMembersHandler(repository).execute(
            ListProjectMembersQuery(
                actor_id=actor_id,
                project_id=project_id,
            )
        )
    )

    assert result == ()
    assert repository.project_id == project_id


def test_session_refresh_is_explicitly_a_command(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()
    principal = SessionPrincipal(user_id, "dev", session_id, None, None, None, (), "")
    state = SessionAuthenticationState(
        Session(session_id, user_id, NOW, NOW, SessionExpiry.from_login(NOW), None, 1),
        AccountSessionDetails(user_id, "dev", True, 1),
        (),
        None,
        "stored-csrf-digest",
    )

    class Repository:
        async def load_authentication_state(self, **values):
            self.values = values
            return state

        async def save(self, _session):
            raise AssertionError("unchanged session should not be saved")

    repository = Repository()

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return NOW

    monkeypatch.setattr(authenticate_session_module, "datetime", FixedDateTime)
    result = asyncio.run(
        AuthenticateSessionHandler(
            repository, SimpleNamespace(digest=lambda value: f"digest:{value}")
        ).execute(AuthenticateSessionQuery(session_token="private-session"))
    )

    assert result == principal
    assert repository.values == {
        "token_digest": "digest:private-session",
        "project_id": None,
        "lock_for_mutation": False,
    }
    assert "private-session" not in repr(AuthenticateSessionQuery(session_token="private-session"))


def test_session_mutation_requires_explicit_csrf_even_when_token_is_absent(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()
    principal = SessionPrincipal(user_id, "dev", session_id, None, None, None, (), "")

    class Repository:
        async def load_authentication_state(self, **values):
            self.values = values
            return principal

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return NOW

    monkeypatch.setattr(authenticate_session_module, "datetime", FixedDateTime)
    repository = Repository()
    handler = AuthenticateSessionHandler(
        repository, SimpleNamespace(digest=lambda value: f"digest:{value}")
    )
    with pytest.raises(SessionAuthenticationRejected):
        asyncio.run(
            handler.execute(AuthenticateSessionQuery(session_token="private-session", mutate=True))
        )
    assert not hasattr(repository, "values")


def test_valid_session_authenticates_without_membership_in_requested_project(monkeypatch) -> None:
    user_id, session_id, project_id = uuid4(), uuid4(), uuid4()
    state = SessionAuthenticationState(
        Session(session_id, user_id, NOW, NOW, SessionExpiry.from_login(NOW), None, 1),
        AccountSessionDetails(user_id, "dev", True, 1),
        (),
        project_id,
        "stored-csrf-digest",
    )

    class Repository:
        async def load_authentication_state(self, **_values):
            return state

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return NOW

    monkeypatch.setattr(authenticate_session_module, "datetime", FixedDateTime)
    principal = asyncio.run(
        AuthenticateSessionHandler(
            Repository(), SimpleNamespace(digest=lambda value: f"digest:{value}")
        ).execute(
            AuthenticateSessionQuery(
                session_token="private-session",
                project_id=project_id,
            )
        )
    )
    assert principal.user_id == user_id
    assert principal.project_id is None
    assert principal.role is None
    assert principal.memberships == ()


def test_mutation_rejects_mismatched_csrf_digest(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()
    state = SessionAuthenticationState(
        Session(session_id, user_id, NOW, NOW, SessionExpiry.from_login(NOW), None, 1),
        AccountSessionDetails(user_id, "dev", True, 1),
        (),
        None,
        "stored-csrf-digest",
    )

    class Repository:
        async def load_authentication_state(self, **_values):
            return state

        async def save(self, _session):
            raise AssertionError("unchanged session should not be saved")

    class FixedDateTime:
        @staticmethod
        def now(tz=None):
            assert tz is UTC
            return NOW

    monkeypatch.setattr(authenticate_session_module, "datetime", FixedDateTime)
    handler = AuthenticateSessionHandler(
        Repository(),
        SimpleNamespace(
            digest=lambda value: f"digest:{value}",
            matches=lambda _value, _expected: False,
        ),
    )
    with pytest.raises(SessionAuthenticationRejected):
        asyncio.run(
            handler.execute(
                AuthenticateSessionQuery(
                    session_token="private-session",
                    csrf_token="wrong-token",
                    mutate=True,
                )
            )
        )
