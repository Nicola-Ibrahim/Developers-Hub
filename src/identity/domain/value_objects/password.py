"""A plaintext password that satisfies internal account requirements."""

from dataclasses import dataclass, field

from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class Password:
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not 12 <= len(self.value) <= 1024:
            raise IdentityValidationError("Password must contain between 12 and 1024 characters")
