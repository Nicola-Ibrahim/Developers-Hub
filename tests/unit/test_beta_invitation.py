from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.domain.errors import IdentityValidationError
from identity.domain.user.beta_invitation import BetaInvitation
from identity.domain.user.username import Username


def test_beta_invitation_is_one_time_and_expires() -> None:
    now = datetime(2026, 12, 13, tzinfo=UTC)
    invitation = BetaInvitation(
        id=uuid4(),
        username=Username("developer"),
        token_digest="a" * 64,
        created_at=now,
        expires_at=now + timedelta(days=7),
    )

    accepted = invitation.accept(now=now + timedelta(minutes=1))
    assert accepted.accepted_at == now + timedelta(minutes=1)
    with pytest.raises(IdentityValidationError, match="invalid or expired"):
        accepted.accept(now=now + timedelta(minutes=2))
    with pytest.raises(IdentityValidationError, match="invalid or expired"):
        invitation.accept(now=invitation.expires_at)
