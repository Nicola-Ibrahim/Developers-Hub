"""Typed input and output for policy decisions."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthorizationRequest:
    subject_id: UUID
    action: str
    resource_kind: str
    subject_type: Literal["user", "system"] = "user"
    resource_id: UUID | None = None
    project_id: UUID | None = None
    role: str | None = None
    owner_id: UUID | None = None
    target_exists: bool | None = None
    repository_role: str | None = None
    requested_project_id: UUID | None = None
    organization_id: UUID | None = None
    organization_role: str | None = None
    invited_user_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    allowed: bool
    policy_revision: str | None = None
    reason: str | None = None
    visibility: Literal["all", "assigned"] | None = None
