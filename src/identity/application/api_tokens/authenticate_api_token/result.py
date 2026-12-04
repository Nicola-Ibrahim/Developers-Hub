"""Authenticated API identity returned to the application boundary."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    user_id: UUID
    project_id: UUID
    token_id: UUID
    role: Literal["developer", "admin"]
    scopes: frozenset[str]
