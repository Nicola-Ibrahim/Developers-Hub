"""HTTP models for personal tokens."""

from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class CreatePersonalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    scopes: list[str]
    hours: int = Field(ge=1, le=720)


class PersonalTokenResponse(BaseModel):
    id: UUID
    name: str
    project_id: UUID
    scopes: list[str]
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None


class PersonalTokenSecretResponse(PersonalTokenResponse):
    secret: str = Field(repr=False)


class PersonalTokenPageResponse(BaseModel):
    items: list[PersonalTokenResponse]
    next_cursor: str | None
