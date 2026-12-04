from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.domain.records import SecurityActivity
from shared.mediator import Query


class SecurityHistoryQuery(BaseModel, Query[tuple[SecurityActivity, ...]]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID
    limit: int = 100
    before: tuple[datetime, UUID] | None = None
    action: str | None = None
    since: datetime | None = None
    until: datetime | None = None
