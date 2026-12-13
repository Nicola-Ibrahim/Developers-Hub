"""Bounded, authorized delivery status streams for HTTP consumers."""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

from fastapi import Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

_POLL_INTERVAL_SECONDS = 1.0
_MAX_STREAM_SECONDS = 15 * 60


async def stream_delivery_progress(
    *,
    request: Request,
    fetch_snapshot: Callable[[], Awaitable[BaseModel]],
    terminal_statuses: frozenset[str],
    last_event_id: str | None,
    resource_name: str,
) -> StreamingResponse:
    """Stream authorized snapshots; the callback executes the scoped Get query per poll."""
    await fetch_snapshot()

    async def stream() -> AsyncIterator[str]:
        previous_revision = last_event_id
        deadline = asyncio.get_running_loop().time() + _MAX_STREAM_SECONDS

        while asyncio.get_running_loop().time() < deadline:
            if await request.is_disconnected():
                return

            snapshot = await fetch_snapshot()
            payload = snapshot.model_dump(mode="json")
            revision = _snapshot_revision(payload)
            status_value = payload.get("status")
            if not isinstance(status_value, str):
                raise ValueError("Delivery progress snapshot has no status.")

            if revision != previous_revision:
                event_name = (
                    f"{resource_name}.terminal"
                    if status_value in terminal_statuses
                    else f"{resource_name}.snapshot"
                )
                yield _sse_event(event_name, revision, payload)
                previous_revision = revision

            if status_value in terminal_statuses:
                return

            yield ": keep-alive\n\n"
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)

        yield _sse_event(
            "stream.timeout",
            _snapshot_revision({"resource": resource_name, "at": datetime.now(UTC).isoformat()}),
            {"resource": resource_name},
        )

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def _snapshot_revision(payload: dict[str, object]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _sse_event(event: str, event_id: str, payload: dict[str, object]) -> str:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return f"id: {event_id}\nevent: {event}\ndata: {data}\n\n"
