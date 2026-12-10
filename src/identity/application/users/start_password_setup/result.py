from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PasswordSetupStarted:
    user_id: UUID
    secret: str = field(repr=False)
