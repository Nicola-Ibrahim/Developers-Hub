from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.domain.aggregates.session import Session
from identity.domain.aggregates.user import User
from identity.domain.errors import IdentityValidationError
from identity.domain.value_objects.display_name import DisplayName
from identity.domain.value_objects.username import Username

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_user_owns_profile_activation_and_security_version_transitions() -> None:
    user = User.register(uuid4(), Username(" Developer "), NOW)
    assert user.username.value == "developer"
    assert user.is_active
    assert user.security_version == 1
    assert user.accepts_credentials(password_matches=True)
    assert not user.accepts_credentials(password_matches=False)

    updated = user.update_profile("Alice Developer")
    assert updated.display_name == DisplayName("Alice Developer")
    changed = updated.change_password()
    assert changed.security_version == 2
    deactivated = changed.deactivate()
    assert not deactivated.is_active
    assert deactivated.security_version == 3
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
        user.deactivate().change_password()


def test_session_ownership_security_version_expiry_and_revocation() -> None:
    user = User.register(uuid4(), Username("developer"), NOW)
    session = Session.start(uuid4(), user, NOW)
    assert session.is_valid(user=user, now=NOW)
    assert not session.is_valid(user=User.register(uuid4(), Username("other"), NOW), now=NOW)
    assert not session.is_valid(user=user.change_password(), now=NOW)
    assert not session.is_valid(user=user.deactivate(), now=NOW)
    assert not session.is_valid(user=user, now=NOW + timedelta(minutes=30))
    assert not replace(session, revoked_at=NOW).is_valid(user=user, now=NOW)

    refreshed = session.refresh(NOW + timedelta(minutes=6))
    assert refreshed.last_seen_at == NOW + timedelta(minutes=6)
    assert refreshed.expiry.idle_at == NOW + timedelta(minutes=36)
