from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from identity.domain.interfaces.user_repository import UserProfile
from shared.mediator import Query


class GetProfileQuery(BaseModel, Query[UserProfile]):
    authorization_action: ClassVar[str] = "identity.profile.get"
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)
