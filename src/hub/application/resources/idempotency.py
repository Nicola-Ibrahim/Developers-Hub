"""Stable request fingerprint encoding for persisted resource idempotency records."""

import hashlib
import json
from dataclasses import asdict, is_dataclass
from typing import Any, cast


def request_fingerprint(value: object) -> str:
    """Hash the persisted ledger encoding; changing it would break request replay."""
    if isinstance(value, type) or not is_dataclass(value):
        raise TypeError("Resource request fingerprints require a dataclass value")
    payload = json.dumps(asdict(cast(Any, value)), sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()
