"""Typed input and output for policy decisions."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthorizationRequest:
    subject_id: UUID
    action: str
    resource_kind: str
    resource_id: UUID | None = None
    project_id: UUID | None = None
    subject_project_id: UUID | None = None
    role: str | None = None
    scopes: tuple[str, ...] = ()
    owner_id: UUID | None = None
    target_exists: bool | None = None
    repository_role: str | None = None


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    allowed: bool
    policy_revision: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class TrustedIdentity:
    actor_id: UUID
    project_id: UUID | None
    role: str | None
    scopes: tuple[str, ...]
