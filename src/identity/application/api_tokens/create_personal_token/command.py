from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.shared.results import PersonalTokenIssued
from shared.mediator import Command


class CreatePersonalTokenCommand(BaseModel, Command[PersonalTokenIssued]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID
    project_id: UUID | None
    name: str
    scopes: tuple[str, ...]
    hours: int
