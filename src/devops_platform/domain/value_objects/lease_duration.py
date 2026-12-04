"""Bounded lease duration accepted by resource and preview workflows."""

from dataclasses import dataclass

from devops_platform.domain.errors import LeaseViolation


@dataclass(frozen=True, slots=True)
class LeaseDuration:
    seconds: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.seconds, bool)
            or not isinstance(self.seconds, int)
            or not 60 <= self.seconds <= 86400
        ):
            raise LeaseViolation("Lease duration must be between 60 and 86400 seconds.")
