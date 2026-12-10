from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.infra.security.jwt import JwtSessionTokens


def test_browser_session_jwt_requires_intact_signature() -> None:
    tokens = JwtSessionTokens("test-signing-material-" * 3)
    now = datetime.now(UTC)
    user_id, session_id = uuid4(), uuid4()
    token = tokens.issue(str(user_id), session_id, now, now + timedelta(minutes=1))
    assert tokens.principal(token) == (user_id, session_id)
    assert tokens.principal(token) == (user_id, session_id)

    header, payload, signature = token.split(".")
    changed = ("A" if signature[0] != "A" else "B") + signature[1:]
    assert tokens.principal(f"{header}.{payload}.{changed}") is None
    assert tokens.principal("old-opaque-cookie") is None


def test_browser_session_jwt_rejects_expired_token() -> None:
    tokens = JwtSessionTokens("test-signing-material-" * 3)
    now = datetime.now(UTC)
    token = tokens.issue(
        str(uuid4()), uuid4(), now - timedelta(minutes=2), now - timedelta(minutes=1)
    )
    assert tokens.principal(token) is None


@pytest.mark.parametrize(
    "token",
    ["", "not-a-jwt", "a.b.c", "..", "eyJhbGciOiJub25lIn0.eyJzdWIiOiJhY2NvdW50In0."],
)
def test_browser_session_jwt_rejects_hostile_malformed_tokens(token: str) -> None:
    tokens = JwtSessionTokens("test-signing-material-" * 3)
    assert tokens.principal(token) is None
