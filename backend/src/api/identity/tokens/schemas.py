"""HTTP models for personal tokens."""

from uuid import UUID

from pydantic import BaseModel, Field


class CreateTokenBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str]
    hours: int = Field(ge=1, le=720)


class PersonalTokenView(BaseModel):
    id: UUID
    name: str
    projectId: UUID
    scopes: list[str]
    expiresAt: str
    revokedAt: str | None


class PersonalTokenSecretView(PersonalTokenView):
    secret: str = Field(repr=False)
