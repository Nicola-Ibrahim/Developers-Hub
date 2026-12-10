from dataclasses import dataclass, field
from datetime import datetime

from identity.contracts import AuthenticatedPrincipal


@dataclass(frozen=True, slots=True)
class LoginRejected:
    """A rejected login whose attempt has been persisted by the Module."""


@dataclass(frozen=True)
class LoginResult:
    session_token: str = field(repr=False)
    csrf_token: str = field(repr=False)
    principal: AuthenticatedPrincipal
    absolute_expires_at: datetime
