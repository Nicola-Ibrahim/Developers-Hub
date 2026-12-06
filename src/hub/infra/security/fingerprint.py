"""Stable request fingerprint encodings for resource idempotency."""

import hashlib
import json
from dataclasses import asdict, is_dataclass
from typing import Any, cast

from hub.application.interfaces.resources import RequestFingerprint


class Sha256RequestFingerprint(RequestFingerprint):
    def for_value(self, value: object) -> str:
        if is_dataclass(value):
            encoded = asdict(cast(Any, value))
        else:
            encoded = vars(value)
        payload = json.dumps(encoded, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(payload.encode()).hexdigest()


class ResourceLedgerRequestFingerprint(RequestFingerprint):
    """Keep the persisted resource request hash encoding stable."""

    def for_value(self, value: object) -> str:
        if isinstance(value, type) or not is_dataclass(value):
            raise TypeError("Resource request fingerprints require a dataclass value")
        payload = json.dumps(asdict(cast(Any, value)), sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()
