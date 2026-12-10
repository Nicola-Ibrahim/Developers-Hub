from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from identity.domain.records import AccountProfile
from shared.mediator import Query


class GetProfileQuery(BaseModel, Query[AccountProfile]):
    authorization_action: ClassVar[str] = "identity.profile.get"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
