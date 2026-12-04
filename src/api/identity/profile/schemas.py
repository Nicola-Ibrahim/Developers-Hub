from uuid import UUID

from pydantic import AwareDatetime, Field

from api.core.schemas import Contract


class ProfileResponse(Contract):
    user_id: UUID
    user_name: str
    display_name: str | None


class UpdateProfileRequest(Contract):
    display_name: str | None = Field(max_length=100)


class SecurityActivityResponse(Contract):
    id: UUID
    action: str
    outcome: str
    created_at: AwareDatetime


class SecurityActivityPageResponse(Contract):
    items: list[SecurityActivityResponse]
    next_cursor: str | None
