"""HTTP models for browser authentication."""

from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024, repr=False)


class BetaInvitationAcceptanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    secret: str = Field(min_length=32, max_length=256, repr=False)
    password: str = Field(min_length=1, max_length=1024, repr=False)


class BrowserPrincipalResponse(BaseModel):
    user_id: UUID
    session_id: UUID


class BrowserPrincipalIdentityResponse(BaseModel):
    user_id: UUID
    session_id: UUID


class BrowserIdentityResponse(BaseModel):
    principal: BrowserPrincipalIdentityResponse


class BrowserSessionResponse(BaseModel):
    csrf_token: str = Field(repr=False)
    principal: BrowserPrincipalResponse


class LoginResponse(BrowserSessionResponse):
    absolute_expires_at: AwareDatetime


class LogoutAllResponse(BaseModel):
    revoked: int
