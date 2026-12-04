"""A normalized label for a personal API token."""

from dataclasses import dataclass

from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class PersonalTokenName:
    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip()
        if not normalized or len(normalized) > 100:
            raise IdentityValidationError("Invalid token name or duration")
        object.__setattr__(self, "value", normalized)
