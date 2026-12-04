from pydantic import BaseModel, ConfigDict, Field

from identity.application.api_tokens.authenticate_api_token.result import AuthenticatedPrincipal
from shared.mediator import Query


class AuthenticateApiTokenQuery(BaseModel, Query[AuthenticatedPrincipal]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    token: str | None = Field(repr=False)
