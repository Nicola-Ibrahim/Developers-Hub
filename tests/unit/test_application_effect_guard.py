"""Competing application steps cannot race Docker replacement or completion."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

from devops_platform.application.interfaces.software_delivery import (
    DeliveryClaim,
    DeliveryResult,
)
from devops_platform.infra.provisioning.workers.application_host import ApplicationDeliveryHost


def test_application_effect_and_completion_keep_exclusive_ownership():
    async def exercise():
        application_id = uuid4()
        claims = [
            DeliveryClaim(
                uuid4(),
                application_id,
                uuid4(),
                uuid4(),
                uuid4(),
                "app",
                "python-fastapi",
                "1.0.0",
                "deployment",
                "key",
                uuid4(),
                1,
                {},
            )
            for _ in range(2)
        ]
        locked, effects_started, finish = False, asyncio.Event(), asyncio.Event()
        failures, completions = [], []

        @asynccontextmanager
        async def guard(_application_id):
            nonlocal locked
            if locked:
                yield False
            else:
                locked = True
                try:
                    yield True
                finally:
                    locked = False

        class Repository:
            async def expire_previews(self, *_args):
                return 0

            async def claim_step_by_id(self, step_id, *_args):
                claim = claims.pop(0)
                assert claim.step_id == step_id
                return claim

            async def effect_is_current(self, *_args):
                assert locked
                return True

            async def fail_step(self, claim, code, *_args):
                failures.append(code)
                return True

            async def complete_step(self, claim, result, now):
                assert locked
                completions.append(claim.step_id)
                return True

        class UseCase:
            async def execute(self, *_args):
                assert locked
                effects_started.set()
                await finish.wait()
                return DeliveryResult()

        class Service(ApplicationDeliveryHost):
            async def _worker_transaction(self, action, present):
                return present(await action(Repository()))

            def _effect_executor(self):
                return UseCase()

        service = Service(
            None, lambda: datetime.now(UTC), None, None, None, None, effect_guard=guard
        )
        first = asyncio.create_task(service.process_step(claims[0].step_id))
        await asyncio.wait_for(effects_started.wait(), timeout=1)
        second_step_id = claims[0].step_id
        assert await service.process_step(second_step_id)
        assert failures == ["application_busy"]
        assert not completions
        finish.set()
        assert await first
        assert len(completions) == 1
        assert not locked

    asyncio.run(exercise())


def test_delivery_host_claims_the_requested_durable_step():
    async def exercise():
        step_id = uuid4()
        received = []

        class Repository:
            async def claim_step_by_id(self, requested_id, *_args):
                received.append(requested_id)
                return None

        class Service(ApplicationDeliveryHost):
            async def _worker_transaction(self, action, present):
                return present(await action(Repository()))

        service = Service(
            None, lambda: datetime.now(UTC), None, None, None, None, effect_guard=None
        )
        assert not await service.process_step(step_id)
        assert received == [step_id]

    asyncio.run(exercise())


def test_process_step_executes_only_the_requested_claim():
    async def exercise():
        step_id, application_id = uuid4(), uuid4()
        claim = DeliveryClaim(
            step_id,
            application_id,
            uuid4(),
            uuid4(),
            uuid4(),
            "app",
            "python-fastapi",
            "1.0.0",
            "repository",
            "idempotency-key",
            uuid4(),
            1,
            {},
        )
        claimed_ids, executed_ids, completed_ids = [], [], []

        @asynccontextmanager
        async def guard(_application_id):
            yield True

        class Repository:
            async def claim_step_by_id(self, requested_id, *_args):
                claimed_ids.append(requested_id)
                return claim

            async def effect_is_current(self, current_claim, *_args):
                assert current_claim == claim
                return True

            async def complete_step(self, current_claim, *_args):
                completed_ids.append(current_claim.step_id)
                return True

        class UseCase:
            async def execute(self, current_claim):
                executed_ids.append(current_claim.step_id)
                return DeliveryResult(repository_url="https://example.test/repository")

        class Service(ApplicationDeliveryHost):
            async def _worker_transaction(self, action, present):
                return present(await action(Repository()))

            def _effect_executor(self):
                return UseCase()

        service = Service(
            None, lambda: datetime.now(UTC), None, None, None, None, effect_guard=guard
        )
        assert await service.process_step(step_id)
        assert claimed_ids == [step_id]
        assert executed_ids == [step_id]
        assert completed_ids == [step_id]

    asyncio.run(exercise())


def test_delivery_recovery_expires_previews_then_lists_due_step_ids():
    async def exercise():
        expected = [(uuid4(), 0), (uuid4(), 2)]
        calls = []

        class Repository:
            async def expire_previews(self, now, limit):
                calls.append(("expire", limit))
                return 0

            async def due_step_ids(self, now, limit):
                calls.append(("due", limit))
                return expected

        class Service(ApplicationDeliveryHost):
            async def _worker_transaction(self, action, present):
                return present(await action(Repository()))

        service = Service(
            None, lambda: datetime.now(UTC), None, None, None, None, effect_guard=None
        )
        assert await service.due_delivery_step_ids(limit=2) == expected
        assert calls == [("expire", 2), ("due", 2)]

    asyncio.run(exercise())
