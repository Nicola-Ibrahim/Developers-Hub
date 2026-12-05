"""Taskiq process composition stays independent from the HTTP application."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from taskiq_redis import ListRedisScheduleSource, RedisStreamBroker

from shared.backend.runtime import WorkerBackendRuntime, WorkerBackendSettings
from shared.db.settings import DatabaseSettings
from shared.outbox import OutboxRelay
from shared.taskiq.broker import broker
from shared.taskiq.publisher import TaskiqOutboxPublisher
from taskiq_scheduler import scheduler

BACKEND = Path(__file__).parents[2]
SRC = BACKEND / "src"
DATABASE_URL = "postgresql+psycopg://runtime:runtime@127.0.0.1:5432/runtime_test"


def _isolated_environment() -> dict[str, str]:
    environment = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "SYSTEMROOT")
        if key in os.environ
    }
    environment["DATABASE_URL"] = DATABASE_URL
    environment["TASKIQ_REDIS_URL"] = "redis://127.0.0.1:6379/15"
    # Deliberately omit BACKEND_TOKEN_PEPPER: the worker does not need API credentials.
    environment.pop("BACKEND_TOKEN_PEPPER", None)
    return environment


def _run_isolated_script(script: str, *arguments: str) -> None:
    result = subprocess.run(
        [sys.executable, "-I", "-c", script, str(SRC), *arguments],
        cwd=BACKEND,
        env=_isolated_environment(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("entrypoint", ("taskiq_worker", "taskiq_scheduler"))
def test_taskiq_entrypoints_do_not_import_api_or_fastapi_composition(entrypoint: str) -> None:
    script = """
import importlib,sys
sys.path.insert(0,sys.argv[1])
importlib.import_module(sys.argv[2])
forbidden = [
    name for name in sys.modules
    if name == 'api' or name.startswith('api.')
    or name == 'dishka.integrations.fastapi'
    or name.startswith('dishka.integrations.fastapi.')
]
assert not forbidden, f'HTTP application modules loaded: {forbidden}'
"""
    _run_isolated_script(script, entrypoint)


def test_api_app_lifecycle_does_not_load_taskiq_or_redis() -> None:
    script = """
import sys
sys.path.insert(0,sys.argv[1])
from fastapi.testclient import TestClient
from api.app import create_app
from api.settings.config import APISettings
from backend_settings import BackendSettings
from shared.db.settings import DatabaseSettings
app = create_app(
    BackendSettings(token_pepper='isolated-runtime-test-pepper-' * 2),
    database_settings=DatabaseSettings(database_url=sys.argv[2]),
    api_settings=APISettings(),
)
with TestClient(app):
    pass
forbidden = [
    name for name in sys.modules
    if name == 'taskiq' or name.startswith('taskiq.')
    or name == 'taskiq_redis' or name.startswith('taskiq_redis.')
    or name == 'shared.taskiq' or name.startswith('shared.taskiq.')
    or name == 'dishka.integrations.taskiq'
]
assert not forbidden, f'Taskiq modules loaded in API process: {forbidden}'
"""
    _run_isolated_script(script, DATABASE_URL)


def test_worker_runtime_starts_closes_and_can_restart_without_external_connections() -> None:
    async def cycle() -> None:
        runtime = WorkerBackendRuntime(
            WorkerBackendSettings(),
            database_settings=DatabaseSettings(database_url=DATABASE_URL),
        )
        await runtime.start()
        assert isinstance(await runtime.container.get(AsyncEngine), AsyncEngine)
        # Resolving the relay validates worker-specific Dishka bindings without
        # opening a database connection or connecting to Redis.
        assert isinstance(await runtime.container.get(OutboxRelay), OutboxRelay)
        await runtime.close()

    asyncio.run(cycle())
    # A fresh worker process gets a fresh container and engine after restart.
    asyncio.run(cycle())


def test_outbox_publisher_dispatches_through_taskiq_kicker_with_stable_id() -> None:
    message_id = uuid4()
    calls: list[tuple[str, dict[str, str]]] = []

    class FakeKicker:
        task_id: str | None = None

        def with_task_id(self, task_id: str) -> "FakeKicker":
            self.task_id = task_id
            return self

        async def kiq(self, **payload: str) -> None:
            assert self.task_id is not None
            calls.append((self.task_id, payload))

    class FakeTask:
        async def kicker(self) -> FakeKicker:
            return FakeKicker()

    async def publish() -> None:
        publisher = TaskiqOutboxPublisher(
            lambda topic: FakeTask() if topic == "resource.process" else None
        )
        await publisher.publish("resource.process", {"operation_id": "operation-1"}, message_id)

    asyncio.run(publish())

    assert calls == [(str(message_id), {"operation_id": "operation-1"})]


def test_shared_stream_broker_and_scheduler_register_subdomain_tasks() -> None:
    assert isinstance(broker, RedisStreamBroker)
    assert isinstance(scheduler.sources[0], ListRedisScheduleSource)
    assert broker.find_task("shared.outbox.publish_due") is not None
    assert broker.find_task("devops_platform.resources.process_operation") is not None
    assert broker.find_task("devops_platform.applications.process_delivery_step") is not None
