"""Approved API token capabilities."""

from dataclasses import dataclass

from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class TokenScopes:
    values: tuple[str, ...]

    def __post_init__(self) -> None:
        if (
            not self.values
            or any(not isinstance(value, str) or not value for value in self.values)
            or len(self.values) != len(set(self.values))
        ):
            raise IdentityValidationError("Invalid token scopes")

    @classmethod
    def select(
        cls,
        requested: tuple[str, ...] | None,
        *,
        allowed: tuple[str, ...],
        defaults: tuple[str, ...],
    ) -> "TokenScopes":
        values = defaults if requested is None else requested
        if not values or not set(values) <= set(allowed):
            raise IdentityValidationError("Invalid token scopes")
        return cls(tuple(dict.fromkeys(values)))
