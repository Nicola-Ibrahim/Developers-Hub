"""Typed outcomes returned by Identity command handlers."""

from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class UserCreated:
    user_id: UUID
    user_name: str


@dataclass(frozen=True, slots=True)
class UserStatusChanged:
    user_id: UUID
    active: bool
    changed: bool


@dataclass(frozen=True, slots=True)
class PasswordSetupStarted:
    user_id: UUID
    secret: str = field(repr=False)
