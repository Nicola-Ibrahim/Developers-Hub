"""Database connection settings, independent from API and backend behavior."""

import os
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="",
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
        path = os.environ.get("DATABASE_URL_FILE")
        if path and not values.get("database_url"):
            with Path(path).open() as source:
                value = source.read(4097).strip()
            if not value or len(value) > 4096:
                raise ValueError("Invalid database configuration file")
            values["database_url"] = value
        return values

    database_url: SecretStr = Field(validation_alias=AliasChoices("DATABASE_URL", "database_url"))
    database_connect_timeout: int = Field(
        default=3, ge=1, le=30, validation_alias="DATABASE_CONNECT_TIMEOUT"
    )
    database_pool_size: int = Field(default=5, ge=1, le=100, validation_alias="DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(
        default=5, ge=0, le=100, validation_alias="DATABASE_MAX_OVERFLOW"
    )
    database_pool_timeout: int = Field(
        default=30, ge=1, le=300, validation_alias="DATABASE_POOL_TIMEOUT"
    )
    database_pool_recycle_seconds: int = Field(
        default=1800, ge=-1, le=86400, validation_alias="DATABASE_POOL_RECYCLE_SECONDS"
    )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except Exception:
            raise ValueError("A valid PostgreSQL connection URL is required") from None
        if url.drivername == "postgresql":
            return SecretStr(
                url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)
            )
        if url.drivername != "postgresql+psycopg":
            raise ValueError("Use the postgresql+psycopg driver")
        return value
