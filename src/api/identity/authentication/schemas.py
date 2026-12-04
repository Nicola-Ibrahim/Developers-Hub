"""HTTP models for browser authentication."""

from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024, repr=False)
    project_id: UUID | None = None


class SelectProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID


class BrowserMembershipResponse(BaseModel):
    project_id: UUID
    project_name: str
    role: str


class BrowserPrincipalResponse(BaseModel):
    user_id: UUID
    user_name: str
    session_id: UUID
    project_id: UUID | None
    project_name: str | None
    role: str | None
    scopes: list[str]
    csrf_token: str = Field(repr=False)
    memberships: list[BrowserMembershipResponse]


class BrowserPrincipalIdentityResponse(BaseModel):
    user_id: UUID
    user_name: str
    session_id: UUID
    project_id: UUID | None
    project_name: str | None
    role: str | None
    scopes: list[str]
    memberships: list[BrowserMembershipResponse]


class BrowserIdentityResponse(BaseModel):
    principal: BrowserPrincipalIdentityResponse


class BrowserSessionResponse(BaseModel):
    csrf_token: str = Field(repr=False)
    principal: BrowserPrincipalResponse


class LoginResponse(BrowserSessionResponse):
    absolute_expires_at: AwareDatetime


class LogoutAllResponse(BaseModel):
    revoked: int
