"""Configuration for the shared background-task transport."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class TaskiqSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TASKIQ_",
        env_ignore_empty=True,
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
        populate_by_name=True,
    )

    redis_url: SecretStr
    queue_name: str = Field(min_length=1, max_length=128)
    consumer_group: str = Field(min_length=1, max_length=128)
    max_connections: int = Field(ge=2, le=500)
    stream_max_length: int = Field(ge=1_000, le=10_000_000)
    # Work leases in PostgreSQL prevent duplicate effects. Stream reclaim makes
    # messages recoverable after a worker crash; the domain recovery scan is the
    # final repair path if a task outlives this idle window.
    idle_timeout_ms: int = Field(ge=1_000, le=86_400_000)
    reclaim_lock_timeout_seconds: float = Field(gt=0, le=300)
    outbox_batch_size: int = Field(ge=1, le=1000)
    outbox_lease_seconds: int = Field(ge=1, le=3600)
    outbox_retry_delay_seconds: int = Field(ge=1, le=3600)
    recovery_rearm_seconds: int = Field(ge=30, le=86_400)
    retry_count: int = Field(ge=1, le=20)
    retry_delay_seconds: int = Field(ge=1, le=3600)
    retry_max_delay_seconds: int = Field(ge=1, le=86_400)
