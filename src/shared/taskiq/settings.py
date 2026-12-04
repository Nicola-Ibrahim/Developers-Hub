"""Configuration for the shared background-task transport."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class TaskiqSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TASKIQ_",
        env_file=None,
        env_ignore_empty=True,
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
        populate_by_name=True,
    )

    redis_url: SecretStr = Field(default=SecretStr("redis://redis:6379/0"))
    queue_name: str = Field(default="devops-hub:tasks", min_length=1, max_length=128)
    consumer_group: str = Field(default="devops-hub-workers", min_length=1, max_length=128)
    max_connections: int = Field(default=20, ge=2, le=500)
    stream_max_length: int = Field(default=100_000, ge=1_000, le=10_000_000)
    # Work leases in PostgreSQL prevent duplicate effects. Stream reclaim makes
    # messages recoverable after a worker crash; the domain recovery scan is the
    # final repair path if a task outlives this idle window.
    idle_timeout_ms: int = Field(default=3_600_000, ge=1_000, le=86_400_000)
    reclaim_lock_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    outbox_batch_size: int = Field(default=100, ge=1, le=1000)
    outbox_lease_seconds: int = Field(default=60, ge=1, le=3600)
    outbox_retry_delay_seconds: int = Field(default=5, ge=1, le=3600)
    recovery_rearm_seconds: int = Field(default=300, ge=30, le=86_400)
    retry_count: int = Field(default=5, ge=1, le=20)
    retry_delay_seconds: int = Field(default=5, ge=1, le=3600)
    retry_max_delay_seconds: int = Field(default=120, ge=1, le=86_400)
