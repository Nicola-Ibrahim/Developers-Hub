from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.domain.aggregates.api_token import (
    ApiTokenAuthenticationDetails,
)
from identity.domain.aggregates.session import Session
from identity.domain.aggregates.user import User
from identity.domain.errors import AuthenticationRejected, IdentityValidationError
from identity.domain.policies.account_deactivation import AccountDeactivationPolicy
from identity.domain.value_objects.credential_version import CredentialVersion
from identity.domain.value_objects.session_expiry import SessionExpiry
from identity.domain.value_objects.user_name import UserName


def test_identity_account_preserves_active_and_credential_version_fence() -> None:
    account = User(
        id=uuid4(),
        user_name=UserName(" Developer "),
        credential_version=CredentialVersion(3),
        active=True,
    )

    assert account.accepts_credentials(password_matches=True)
    assert not account.accepts_credentials(password_matches=False)
    assert account.credential_version.value == 3
    assert account.credential_version.next() == CredentialVersion(4)


def test_account_deactivation_preserves_a_project_admin_and_detects_scope_races() -> None:
    project_id = uuid4()
    policy = AccountDeactivationPolicy()
    with pytest.raises(IdentityValidationError, match="retain at least one"):
        policy.require_safe_deactivation(
            locked_project_ids=(project_id,),
            current_project_ids=(project_id,),
            membership_facts=((project_id, "admin", 1),),
        )

    policy.require_safe_deactivation(
        locked_project_ids=(project_id,),
        current_project_ids=(project_id,),
        membership_facts=((project_id, "admin", 2),),
    )
    with pytest.raises(IdentityValidationError, match="changed concurrently"):
        policy.require_safe_deactivation(
            locked_project_ids=(),
            current_project_ids=(project_id,),
            membership_facts=((project_id, "developer", 1),),
        )


def test_token_authentication_returns_identity_owned_result() -> None:
    user_id, project_id, token_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)

    identity = ApiTokenAuthenticationDetails(
        token_id=token_id,
        user_id=user_id,
        project_id=project_id,
        role="admin",
        scopes=("resource:read",),
        user_active=True,
        expires_at=now + timedelta(minutes=5),
        revoked_at=None,
    ).authenticate(now)

    assert (identity.user_id, identity.project_id, identity.token_id) == (
        user_id,
        project_id,
        token_id,
    )
    assert identity.scopes == frozenset({"resource:read"})


def test_session_rejects_expiry_revocation_and_credential_changes() -> None:
    from dataclasses import replace

    now = datetime(2026, 1, 1, tzinfo=UTC)
    session = Session(uuid4(), uuid4(), now, now, SessionExpiry.from_login(now), None, 3)
    assert session.accepts(now=now, user_active=True, credential_version=3)
    assert not session.accepts(now=now, user_active=False, credential_version=3)
    assert not session.accepts(now=now, user_active=True, credential_version=4)
    assert not session.accepts(
        now=now + timedelta(minutes=30), user_active=True, credential_version=3
    )
    assert not replace(session, revoked_at=now).accepts(
        now=now, user_active=True, credential_version=3
    )


@pytest.mark.parametrize(
    ("user_active", "revoked_at", "expires_at"),
    [
        (False, None, datetime(2030, 1, 1, tzinfo=UTC)),
        (True, datetime(2025, 1, 1, tzinfo=UTC), datetime(2030, 1, 1, tzinfo=UTC)),
        (True, None, datetime(2025, 1, 1, tzinfo=UTC)),
    ],
)
def test_token_authentication_rejects_unusable_credentials(
    user_active: bool, revoked_at: datetime | None, expires_at: datetime
) -> None:
    with pytest.raises(AuthenticationRejected):
        ApiTokenAuthenticationDetails(
            token_id=uuid4(),
            user_id=uuid4(),
            project_id=uuid4(),
            role="developer",
            scopes=(),
            user_active=user_active,
            expires_at=expires_at,
            revoked_at=revoked_at,
        ).authenticate(datetime(2026, 1, 1, tzinfo=UTC))
