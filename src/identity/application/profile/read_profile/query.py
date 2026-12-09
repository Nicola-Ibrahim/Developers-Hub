from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from identity.domain.records import AccountProfile
from shared.mediator import Query


class ProfileQuery(BaseModel, Query[AccountProfile]):
    authorization_action: ClassVar[str] = "identity.profile.get"
    authorization_resource: ClassVar[str] = "profile"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    actor_id: UUID | None = None
