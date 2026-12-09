from dataclasses import dataclass, field
from datetime import datetime

from identity.domain.records import SessionPrincipal


@dataclass(frozen=True, slots=True)
class LoginRejected:
    """A rejected login whose attempt has been persisted by the Module."""


@dataclass(frozen=True)
class LoginResult:
    session_token: str = field(repr=False)
    csrf_token: str = field(repr=False)
    principal: SessionPrincipal
    absolute_expires_at: datetime
