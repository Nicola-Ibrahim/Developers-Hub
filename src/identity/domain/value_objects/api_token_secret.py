"""Opaque bearer secret accepted for API-token authentication."""

from dataclasses import dataclass, field

from identity.domain.errors import AuthenticationRejected


@dataclass(frozen=True, slots=True)
class ApiTokenSecret:
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not 32 <= len(self.value) <= 256:
            raise AuthenticationRejected()
