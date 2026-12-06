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
    provider_credential_key: SecretStr | None = None
    provider_credential_key_id: str | None = None
    docker_url: str
    postgres_image: str
    advertised_host: str
    local_provider_enabled: bool
    opa_url: str
    github_api_url: str

    @field_validator("docker_url")
    @classmethod
    def trusted_docker_transport(cls, value: str) -> str:
        if not value.startswith("unix://"):
            raise ValueError("Only the configured local Docker socket is currently supported")
        return value
