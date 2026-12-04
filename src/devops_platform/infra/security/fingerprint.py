# ruff: noqa: F401
"""Safe local adapters for approved templates and explicitly configured providers."""

import base64
import hashlib
import hmac
import json
import re
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from devops_platform.application.interfaces.software_delivery import (
    ApplicationDeliveryFailure,
    ApprovedImageCatalog,
    RequestFingerprint,
    TemplateCatalog,
    WebhookSignatureVerifier,
)
from devops_platform.application.software_delivery.shared.models import (
    GeneratedFile,
    TemplateVersion,
)


class Sha256RequestFingerprint(RequestFingerprint):
    """Stable request identity encoding for idempotency conflict checks."""

    def for_value(self, value: object) -> str:
        payload = json.dumps(value.__dict__, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(payload.encode()).hexdigest()


class ResourceLedgerRequestFingerprint(RequestFingerprint):
    """Keep the resource worker's persisted request-hash encoding stable."""

    def for_value(self, value: object) -> str:
        if isinstance(value, type) or not is_dataclass(value):
            raise TypeError("Resource request fingerprints require a dataclass value")
        payload = json.dumps(asdict(cast(Any, value)), sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()
