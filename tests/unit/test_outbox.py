from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hub.infra.persistence.outbox import enqueue_pull_request_preview_cleanup
from hub.infra.task_topics import PULL_REQUEST_PREVIEW_CLEANUP
from shared.outbox.model import OutboxMessage, OutboxStatus
from shared.outbox.relay import OutboxRelay
from shared.outbox.repository import OutboxRepository


class _Transaction:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *_: object) -> None:
        return None


class _Result:
    def __init__(self, value: object | None) -> None:
        self.value = value

    def scalar_one_or_none(self) -> object | None:
        return self.value


class _Session:
    def __init__(self, rows: list[OutboxMessage], *, complete: bool) -> None:
        self.rows = rows
        self.complete = complete
        self.executed = 0

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    def begin(self) -> _Transaction:
        return _Transaction()

    async def scalars(self, _statement: object) -> _ScalarResult:
        return _ScalarResult(self.rows)

    async def execute(self, _statement: object) -> _Result:
        self.executed += 1
        return _Result(uuid4() if self.complete else None)


class _ScalarResult:
    def __init__(self, rows: list[OutboxMessage]) -> None:
        self.rows = rows

    def all(self) -> list[OutboxMessage]:
        return self.rows


class _Sessions:
    def __init__(self, rows: list[OutboxMessage], *, complete: bool) -> None:
        self.rows = rows
        self.complete = complete
        self.created: list[_Session] = []

    def __call__(self) -> _Session:
        session = _Session(self.rows if not self.created else [], complete=self.complete)
        self.created.append(session)
        return session


class _Publisher:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.messages: list[tuple[str, Mapping[str, Any], object]] = []

    async def publish(self, topic: str, payload: Mapping[str, Any], message_id: object) -> None:
        if self.error is not None:
            raise self.error
        self.messages.append((topic, payload, message_id))


class _EnqueueSession:
    def __init__(self) -> None:
        self.statements: list[object] = []

    async def execute(self, statement: object) -> None:
        self.statements.append(statement)


class _ReturningResult:
    def __init__(self, value: object | None) -> None:
        self.value = value

    def scalar_one_or_none(self) -> object | None:
        return self.value


class _RearmSession:
    def __init__(self, result_id: object | None) -> None:
        self.result_id = result_id
        self.statement: object | None = None

    async def execute(self, statement: object) -> _ReturningResult:
        self.statement = statement
        return _ReturningResult(self.result_id)


def _message() -> OutboxMessage:
    return OutboxMessage(
        id=uuid4(),
        topic="devops_platform.resources.process_operation",
        payload={"operation_id": str(uuid4())},
        status=OutboxStatus.PENDING,
    )


def test_enqueue_uses_conflict_safe_deterministic_message_id() -> None:
    async def run() -> None:
        session = _EnqueueSession()
        message_id = uuid4()
        result = await OutboxRepository().enqueue(
            cast(AsyncSession, session),
            "devops_platform.resources.process_operation",
            {"operation_id": str(uuid4())},
            message_id=message_id,
        )

        assert result == message_id
        compiled = str(cast(Any, session.statements[0]).compile(dialect=dialect()))  # type: ignore[no-untyped-call]
        assert "ON CONFLICT (id) DO NOTHING" in compiled

    asyncio.run(run())


def test_pull_request_cleanup_is_deduplicated_in_transactional_outbox() -> None:
    async def run() -> None:
        session = _EnqueueSession()
        delivery_id = uuid4()
        await enqueue_pull_request_preview_cleanup(
            cast(AsyncSession, session),
            provider_repository_id="123456",
            pull_request_number=27,
            delivery_id=delivery_id,
        )

        statement = cast(Any, session.statements[0])
        compiled = statement.compile(dialect=dialect())  # type: ignore[no-untyped-call]
        assert compiled.params["id"] == delivery_id
        assert compiled.params["topic"] == PULL_REQUEST_PREVIEW_CLEANUP
        assert compiled.params["payload"] == {
            "provider_repository_id": "123456",
            "pull_request_number": 27,
        }
        assert "ON CONFLICT (id) DO NOTHING" in str(compiled)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("database_result", "expected"),
    [
        pytest.param("inserted", True, id="first-insert"),
        pytest.param(None, False, id="fresh-published-duplicate"),
        pytest.param("rearmed", True, id="stale-published-rearm"),
        pytest.param(None, False, id="pending-row-no-op"),
        pytest.param(None, False, id="publishing-row-no-op"),
    ],
)
def test_enqueue_or_rearm_uses_published_age_guard(
    database_result: str | None, expected: bool
) -> None:
    async def run() -> None:
        now = datetime(2026, 12, 4, tzinfo=UTC)
        message_id = uuid4()
        session = _RearmSession(message_id if database_result is not None else None)

        result = await OutboxRepository().enqueue_or_rearm(
            cast(AsyncSession, session),
            "devops_platform.resources.process_operation",
            {"operation_id": str(uuid4())},
            message_id,
            now=now,
            cooldown=timedelta(minutes=5),
        )

        assert result is expected
        assert session.statement is not None
        compiled = str(cast(Any, session.statement).compile(dialect=dialect()))  # type: ignore[no-untyped-call]
        assert "ON CONFLICT (id) DO UPDATE" in compiled
        assert "outbox_messages.status =" in compiled
        assert "outbox_messages.published_at <=" in compiled
        assert "claim_token" in compiled

    asyncio.run(run())


def test_relay_publishes_claimed_message_and_marks_it_complete() -> None:
    async def run() -> None:
        message = _message()
        sessions = _Sessions([message], complete=True)
        publisher = _Publisher()
        relay = OutboxRelay(
            cast(async_sessionmaker[AsyncSession], sessions),
            publisher,
            batch_size=10,
            lease=timedelta(seconds=30),
            retry_delay=timedelta(seconds=5),
        )

        result = await relay.publish_due()

        assert result.claimed == result.published == 1
        assert result.failed == 0
        assert publisher.messages == [(message.topic, message.payload, message.id)]
        assert sessions.created[1].executed == 1

    asyncio.run(run())


def test_relay_records_safe_retry_when_broker_publish_fails() -> None:
    async def run() -> None:
        message = _message()
        sessions = _Sessions([message], complete=False)
        publisher = _Publisher(error=RuntimeError("credentials must not be persisted"))
        relay = OutboxRelay(
            cast(async_sessionmaker[AsyncSession], sessions),
            publisher,
            batch_size=10,
            lease=timedelta(seconds=30),
            retry_delay=timedelta(seconds=5),
        )

        result = await relay.publish_due()

        assert result.claimed == 1
        assert result.published == 0
        assert result.failed == 1
        assert sessions.created[1].executed == 1

    asyncio.run(run())


def test_relay_times_out_publication_before_its_claim_lease_expires() -> None:
    async def run() -> None:
        message = _message()
        sessions = _Sessions([message], complete=False)

        class SlowPublisher:
            async def publish(self, topic, payload, message_id) -> None:
                await asyncio.sleep(0.1)

        relay = OutboxRelay(
            cast(async_sessionmaker[AsyncSession], sessions),
            SlowPublisher(),
            batch_size=10,
            lease=timedelta(seconds=0.02),
            retry_delay=timedelta(seconds=5),
        )

        result = await relay.publish_due()

        assert result.claimed == 1
        assert result.published == 0
        assert result.failed == 1
        assert sessions.created[1].executed == 1

    asyncio.run(run())
