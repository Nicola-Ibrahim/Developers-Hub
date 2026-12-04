"""Version used to fence credentials against concurrent changes."""

from dataclasses import dataclass

from identity.domain.errors import IdentityValidationError


@dataclass(frozen=True, slots=True)
class CredentialVersion:
    value: int

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 1:
            raise IdentityValidationError("Credential version must be positive")

    def next(self) -> "CredentialVersion":
        return CredentialVersion(self.value + 1)
