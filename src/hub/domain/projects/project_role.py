"""A role assigned to a project member."""

from dataclasses import dataclass

from hub.domain.errors import InvalidProjectRole


@dataclass(frozen=True, slots=True)
class ProjectRole:
    value: str

    def __post_init__(self) -> None:
        if self.value not in {"developer", "admin"}:
            raise InvalidProjectRole()
