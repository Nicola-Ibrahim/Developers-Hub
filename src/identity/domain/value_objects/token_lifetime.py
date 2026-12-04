"""Maximum supported personal API token lifetime."""

from dataclasses import dataclass

from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class TokenLifetime:
    hours: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.hours, bool)
            or not isinstance(self.hours, int)
            or not 1 <= self.hours <= 720
        ):
            raise IdentityValidationError("Invalid token name or duration")
