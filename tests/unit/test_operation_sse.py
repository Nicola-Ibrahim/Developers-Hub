import json
from typing import Any

from api.platform.operations.routes import _snapshot_revision, _sse_event


def test_sse_snapshot_has_stable_revision_and_standard_frame() -> None:
    payload: dict[str, Any] = {"id": "operation-1", "status": "running"}

    first_revision = _snapshot_revision(payload)
    second_revision = _snapshot_revision({"status": "running", "id": "operation-1"})

    assert first_revision == second_revision
    assert _sse_event("operation.snapshot", first_revision, payload) == (
        f"id: {first_revision}\nevent: operation.snapshot\n"
        f"data: {json.dumps(payload, sort_keys=True, separators=(',', ':'))}\n\n"
    )


def test_sse_snapshot_revision_changes_when_committed_state_changes() -> None:
    running = _snapshot_revision({"id": "operation-1", "status": "running"})
    complete = _snapshot_revision({"id": "operation-1", "status": "succeeded"})

    assert running != complete
