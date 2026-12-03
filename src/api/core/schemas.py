from uuid import UUID

from pydantic import BaseModel, ConfigDict


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ValidationDetail(Contract):
    location: list[str | int]
    code: str


class ErrorResponse(Contract):
    code: str
    message: str
    request_id: UUID
    details: list[ValidationDetail] | None = None
