"""API token eligibility and authenticated principal."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast
from uuid import UUID

from identity.domain.errors import AuthenticationRejected


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: UUID
    project_id: UUID
    token_id: UUID
    role: Literal["developer", "admin"]
    scopes: frozenset[str]


@dataclass(frozen=True)
class ApiTokenAuthenticationDetails:
    token_id: UUID
    user_id: UUID
    project_id: UUID
    role: str | None
    scopes: tuple[str, ...]
    user_active: bool
    expires_at: datetime
    revoked_at: datetime | None

    def authenticate(self, now: datetime) -> AuthenticatedPrincipal:
        role = self.role
        if (
            not self.user_active
            or self.revoked_at is not None
            or self.expires_at <= now
            or role not in {"developer", "admin"}
        ):
            raise AuthenticationRejected()
        return AuthenticatedPrincipal(
            user_id=self.user_id,
            project_id=self.project_id,
            token_id=self.token_id,
            role=cast(Literal["developer", "admin"], role),
            scopes=frozenset(self.scopes),
        )
