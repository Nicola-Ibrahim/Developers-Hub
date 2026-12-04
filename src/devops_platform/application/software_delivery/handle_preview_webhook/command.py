from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from devops_platform.application.software_delivery.shared.models import WebhookResult
from shared.mediator import Command


class ProcessGithubPreviewWebhook(BaseModel, Command[WebhookResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True)

    raw_body: bytes = Field(repr=False)
    signature: str | None = Field(repr=False)
    delivery_id: str | None
    event: str | None
    now: datetime
