"""Runtime configuration for backend services and workers."""

from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class BackendSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BACKEND_",
        env_ignore_empty=True,
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
        populate_by_name=True,
    )

    environment: Literal["local", "test", "server"]
    token_pepper: SecretStr = Field(min_length=32)
    installation_id: UUID | None = None
    resource_key: SecretStr | None = None
    resource_key_id: str
    docker_url: str
    postgres_image: str
    advertised_host: str
    local_provider_enabled: bool
    opa_url: str
    template_root: str | None = None
    github_organization: str | None = None
    github_token: SecretStr | None = None
    github_api_url: str
    github_webhook_secret: SecretStr | None = None
    github_allowed_repository_owner: str | None = None
    preview_owner_id: UUID | None = None
    preview_ttl_seconds: int = Field(ge=60, le=604800)
    approved_local_images: tuple[str, ...]

    @field_validator("docker_url")
    @classmethod
    def trusted_docker_transport(cls, value: str) -> str:
        if not value.startswith("unix://"):
            raise ValueError("Only the configured local Docker socket is currently supported")
        return value
