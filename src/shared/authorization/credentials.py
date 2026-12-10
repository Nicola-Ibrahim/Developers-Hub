"""Credentials supplied by a transport and revalidated by protected operations."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SessionCredentials:
    session_token: str | None = field(repr=False)
    csrf_token: str | None = field(default=None, repr=False)
    csrf_required: bool = False
    lock_session: bool = False


@dataclass
class RequestCredentials:
    identity: SessionCredentials | None = field(default=None, repr=False)
