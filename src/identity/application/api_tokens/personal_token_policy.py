"""Configuration governing scopes available to personal API tokens."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PersonalTokenPolicy:
    allowed_scopes: tuple[str, ...]
