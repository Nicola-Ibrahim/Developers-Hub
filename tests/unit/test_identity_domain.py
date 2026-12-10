from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.domain.authentication.password_setup import PasswordSetup
from identity.domain.errors import IdentityValidationError, SessionAuthenticationRejected
from identity.domain.session.expiry import SessionExpiry
from identity.domain.session.session import Session
from identity.domain.user.profile import DisplayName
from identity.domain.user.user import User
from identity.domain.user.username import Username

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_user_owns_profile_activation_and_security_version_transitions() -> None:
    user = User.register(uuid4(), Username(" Developer "), NOW)
    assert user.username.value == "developer"
    assert user.is_active
    assert user.security_version == 1
    assert user.accepts_credentials(password_matches=True)
    assert not user.accepts_credentials(password_matches=False)

    updated = user.change_display_name("Alice Developer")
    assert updated.display_name == DisplayName("Alice Developer")
    changed = updated.credentials_changed()
    assert changed.security_version == 2
    deactivated = changed.deactivate()
    assert not deactivated.is_active
    assert deactivated.security_version == 3
    with pytest.raises(IdentityValidationError, match="status must be boolean"):
        replace(user, is_active=1)
    assert not deactivated.accepts_credentials(password_matches=True)
    activated = deactivated.activate()
    assert activated.is_active
    assert activated.security_version == 4
    assert activated.activate() is activated


def test_user_rejects_non_positive_security_versions_and_inactive_password_changes() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    with pytest.raises(IdentityValidationError, match="positive integer"):
        replace(user, security_version=0)
    with pytest.raises(IdentityValidationError, match="disabled"):
        user.deactivate().credentials_changed()


def test_session_ownership_security_version_expiry_and_revocation() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    session = Session.start(uuid4(), user, NOW)
    assert session.is_valid(user=user, now=NOW)
    assert not session.is_valid(user=User.register(uuid4(), Username("other"), NOW), now=NOW)
    assert not session.is_valid(user=user.credentials_changed(), now=NOW)
    assert not session.is_valid(user=user.deactivate(), now=NOW)
    assert not session.is_valid(user=user, now=NOW + timedelta(minutes=30))
    assert not replace(session, revoked_at=NOW).is_valid(user=user, now=NOW)

    refreshed = session.refresh(user=user, at=NOW + timedelta(minutes=6))
    assert refreshed.last_seen_at == NOW + timedelta(minutes=6)
    assert refreshed.expiry.idle_at == NOW + timedelta(minutes=36)


def test_session_cannot_refresh_after_expiration_or_revocation() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    session = Session.start(uuid4(), user, NOW)
    expired_at = session.expiry.idle_at
    with pytest.raises(SessionAuthenticationRejected):
        session.refresh(user=user, at=expired_at)
    revoked = session.revoke(NOW + timedelta(minutes=1))
    with pytest.raises(SessionAuthenticationRejected):
        revoked.refresh(user=user, at=NOW + timedelta(minutes=6))


def test_session_rejects_impossible_timestamps() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    session = Session.start(uuid4(), user, NOW)
    with pytest.raises(IdentityValidationError, match="state is invalid"):
        replace(session, revoked_at=NOW - timedelta(seconds=1))
    with pytest.raises(IdentityValidationError, match="state is invalid"):
        replace(session, last_seen_at=session.expiry.idle_at)
    with pytest.raises(IdentityValidationError, match="state is invalid"):
        replace(
            session,
            expiry=SessionExpiry(NOW - timedelta(seconds=1), NOW + timedelta(hours=1)),
        )
    with pytest.raises(IdentityValidationError, match="validation time"):
        session.is_valid(user=user, now=datetime(2026, 1, 1))


def test_password_setup_is_bound_to_active_user_expiry_and_one_time_use() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    setup = PasswordSetup.issue(uuid4(), user, issued_at=NOW, expires_at=NOW + timedelta(hours=1))
    consumed = setup.consume(now=NOW + timedelta(minutes=1), user=user)
    assert consumed is not None
    assert consumed.consumed_at == NOW + timedelta(minutes=1)
    assert consumed.consume(now=NOW + timedelta(minutes=2), user=user) is None
    assert setup.consume(now=NOW + timedelta(hours=1), user=user) is None
    assert setup.consume(now=NOW - timedelta(seconds=1), user=user) is None
    assert setup.consume(now=NOW + timedelta(minutes=1), user=user.deactivate()) is None
    other_user = User.register(uuid4(), Username("other"), NOW)
    assert setup.consume(now=NOW + timedelta(minutes=1), user=other_user) is None


def test_password_setup_distinguishes_expiration_consumption_and_invalidation() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    setup = PasswordSetup.issue(uuid4(), user, issued_at=NOW, expires_at=NOW + timedelta(hours=1))

    invalidated = setup.invalidate(now=NOW + timedelta(hours=2))
    assert invalidated.invalidated_at == NOW + timedelta(hours=2)
    assert invalidated.consumed_at is None
    assert invalidated.consume(now=NOW + timedelta(minutes=1), user=user) is None
    assert invalidated.invalidate(now=NOW + timedelta(hours=3)) == invalidated

    expired = setup
    assert expired.consume(now=NOW + timedelta(hours=1), user=user) is None
    with pytest.raises(IdentityValidationError, match="lifecycle is invalid"):
        replace(setup, consumed_at=NOW + timedelta(hours=1))
