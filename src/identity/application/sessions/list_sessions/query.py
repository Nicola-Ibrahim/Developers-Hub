from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.application.sessions.list_sessions.result import SessionDetails
from shared.mediator import Query


class ListSessionsQuery(BaseModel, Query[tuple[SessionDetails, ...]]):
    authorization_action: ClassVar[str] = "identity.sessions.list"
    authorization_resource: ClassVar[str] = "session"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID | None = None
    current_session_id: UUID | None = None
    limit: int = 50
    before: tuple[datetime, UUID] | None = None
    current: bool | None = None
