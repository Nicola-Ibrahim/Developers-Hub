from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator

from api.core.schemas import Contract


class ProfileResponse(Contract):
    user_id: UUID
    user_name: str
    display_name: str | None


class UpdateProfileRequest(Contract):
    display_name: str | None = Field(max_length=100)

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Display name cannot be blank")
        return value


class SecurityActivityResponse(Contract):
    id: UUID
    action: str
    outcome: str
    created_at: AwareDatetime


class SecurityActivityPageResponse(Contract):
    items: list[SecurityActivityResponse]
    next_cursor: str | None
