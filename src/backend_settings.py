"""Runtime configuration for backend services and workers."""

import json
import os
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class BackendSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BACKEND_",
        env_file=None,
        env_ignore_empty=True,
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
        populate_by_name=True,
    )

    @model_validator(mode="before")
    @classmethod
    def private_file_configuration(cls, data: object) -> object:
        values = dict(data) if isinstance(data, dict) else {}
        for name in (
            "token_pepper",
            "installation_id",
            "resource_key",
            "resource_key_id",
            "github_token",
            "github_webhook_secret",
        ):
            path = os.environ.get(f"BACKEND_{name.upper()}_FILE")
            if path and not values.get(name):
                with Path(path).open() as source:
                    value = source.read(4097).strip()
                if not value or len(value) > 4096:
                    raise ValueError("Invalid private backend configuration file")
                values[name] = value
        return values

    environment: Literal["local", "test", "server"] = "local"
    token_pepper: SecretStr = Field(min_length=32)
    installation_id: UUID | None = None
    resource_key: SecretStr | None = None
    resource_key_id: str = "local"
    docker_url: str = "unix:///var/run/docker.sock"
    postgres_image: str = "postgres:16"
    advertised_host: str = "127.0.0.1"
    local_provider_enabled: bool = False
    opa_url: str = "http://127.0.0.1:8181"
    template_root: str | None = None
    github_organization: str | None = None
    github_token: SecretStr | None = None
    github_api_url: str = "https://api.github.com"
    github_webhook_secret: SecretStr | None = None
    github_allowed_repository_owner: str | None = None
    preview_owner_id: UUID | None = None
    preview_ttl_seconds: int = Field(default=14400, ge=60, le=604800)
    approved_local_images: Annotated[tuple[str, ...], NoDecode] = ()

    @field_validator("docker_url")
    @classmethod
    def trusted_docker_transport(cls, value: str) -> str:
        if not value.startswith("unix://"):
            raise ValueError("Only the configured local Docker socket is currently supported")
        return value

    @field_validator("approved_local_images", mode="before")
    @classmethod
    def parse_approved_local_images(cls, value: object) -> tuple[str, ...]:
        if isinstance(value, str):
            value = _parse_string_list(value)
        if not isinstance(value, (list, tuple)) or any(not isinstance(item, str) for item in value):
            raise ValueError("Approved images must be a comma-separated list or JSON array")
        return tuple(item.strip() for item in value if item.strip())


def _parse_string_list(value: str) -> list[str]:
    stripped = value.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list):
            raise ValueError("Expected a JSON array")
        return parsed
    return [item.strip() for item in stripped.split(",") if item.strip()]
