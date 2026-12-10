import asyncio
from datetime import UTC, datetime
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
from identity.application.authentication import session_validation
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


def test_session_validation_is_internal_and_checks_signed_identity(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()
    state = SessionAuthenticationState(
        Session(session_id, user_id, NOW, NOW, SessionExpiry.from_login(NOW), None, 1),
        AccountSessionDetails(user_id, "dev", True, 1),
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

    monkeypatch.setattr(session_validation, "datetime", FixedDateTime)
    result = asyncio.run(
        session_validation.authenticate_session(
            repository,
            type("Hasher", (), {"digest": lambda _self, value: f"digest:{value}"})(),
            "private-session",
            user_id,
            session_id,
        )
    )

    assert result == SessionPrincipal(user_id, "dev", session_id)
    assert repository.values == {
        "token_digest": "digest:private-session",
        "session_id": session_id,
        "lock_for_mutation": False,
    }


def test_mutating_session_validation_requires_csrf_before_database_access(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()

    class Repository:
        async def load_authentication_state(self, **values):
            self.values = values
            raise AssertionError("missing CSRF must fail before loading session state")

    repository = Repository()
    with pytest.raises(SessionAuthenticationRejected):
        asyncio.run(
            session_validation.authenticate_session(
                repository, object(), "private", user_id, session_id, csrf_required=True
            )
        )
    assert not hasattr(repository, "values")


def test_valid_session_needs_no_project_or_membership_facts(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()
    state = SessionAuthenticationState(
        Session(session_id, user_id, NOW, NOW, SessionExpiry.from_login(NOW), None, 1),
        AccountSessionDetails(user_id, "dev", True, 1),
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

    monkeypatch.setattr(session_validation, "datetime", FixedDateTime)
    principal = asyncio.run(
        session_validation.authenticate_session(
            Repository(),
            type("Hasher", (), {"digest": lambda _self, value: f"digest:{value}"})(),
            "private-session",
            user_id,
            session_id,
        )
    )
    assert principal.user_id == user_id
    assert principal.session_id == session_id


def test_mutation_rejects_mismatched_csrf_digest(monkeypatch) -> None:
    user_id, session_id = uuid4(), uuid4()
    state = SessionAuthenticationState(
        Session(session_id, user_id, NOW, NOW, SessionExpiry.from_login(NOW), None, 1),
        AccountSessionDetails(user_id, "dev", True, 1),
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

    monkeypatch.setattr(session_validation, "datetime", FixedDateTime)
    hasher = type(
        "Hasher",
        (),
        {
            "digest": lambda _self, value: f"digest:{value}",
            "matches": lambda _self, _value, _expected: False,
        },
    )()
    with pytest.raises(SessionAuthenticationRejected):
        asyncio.run(
            session_validation.authenticate_session(
                Repository(),
                hasher,
                "private-session",
                user_id,
                session_id,
                csrf_required=True,
                csrf_token="wrong-token",
            )
        )
