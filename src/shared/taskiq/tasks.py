"""Shared maintenance tasks executed by the Taskiq worker."""

from dishka.integrations.taskiq import FromDishka, inject

from shared.outbox import OutboxRelay
from shared.taskiq.broker import broker


@broker.task(
    task_name="shared.outbox.publish_due",
    schedule=[{"interval": 5}],
    retry_on_error=True,
    max_retries=5,
    delay=5,
)
@inject(patch_module=True)
async def publish_due_outbox_messages(relay: FromDishka[OutboxRelay]) -> None:
    """Publish committed outbox messages to Redis Streams."""
    await relay.publish_due()
