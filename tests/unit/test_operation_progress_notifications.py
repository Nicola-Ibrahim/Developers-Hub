import asyncio
from uuid import UUID

from devops_platform.infra.operation_progress import (
    _PollingOperationProgressSubscription,
    _PostgresOperationProgressSubscription,
)


def test_postgres_subscription_only_wakes_for_its_operation() -> None:
    operation_id = UUID("11111111-1111-4111-8111-111111111111")
    subscription = _PostgresOperationProgressSubscription(operation_id)

    subscription.notify("22222222-2222-4222-8222-222222222222")
    assert asyncio.run(subscription.wait(0.001)) is False

    subscription.notify(str(operation_id))
    assert asyncio.run(subscription.wait(0.001)) is True


def test_polling_subscription_returns_after_recovery_interval() -> None:
    subscription = _PollingOperationProgressSubscription()

    assert asyncio.run(subscription.wait(0.001)) is False
