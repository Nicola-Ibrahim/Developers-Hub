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
    owner_id: UUID | None = None
    target_exists: bool | None = None
    repository_role: str | None = None
    requested_project_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    allowed: bool
    policy_revision: str | None = None
    reason: str | None = None
