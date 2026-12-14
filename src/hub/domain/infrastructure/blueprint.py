"""Versioned, reviewed hosting blueprints and their customer parameters."""

import ipaddress
import re
from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError

_DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_SSH_FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}\Z")


@dataclass(frozen=True, slots=True)
class HostingBlueprint:
    id: str
    version: str
    name: str
    description: str

    def __post_init__(self) -> None:
        if (
            self.id != "fastapi-vps-postgresql"
            or self.version != "1.0.0"
            or self.name != "FastAPI on customer VPS with PostgreSQL"
            or not self.description
        ):
            raise DomainError("Hosting blueprint is unsupported.")


FASTAPI_VPS_POSTGRESQL = HostingBlueprint(
    id="fastapi-vps-postgresql",
    version="1.0.0",
    name="FastAPI on customer VPS with PostgreSQL",
    description=(
        "A customer-owned Docker Compose deployment with separate persistent development "
        "and production environments, PostgreSQL, HTTPS routing, health checks, and backups."
    ),
)


@dataclass(frozen=True, slots=True)
class HostingBlueprintParameters:
    service_id: UUID
    development_environment_id: UUID
    production_environment_id: UUID
    development_server_id: UUID
    production_server_id: UUID
    development_domain: str
    production_domain: str
    development_host_key_fingerprint: str
    production_host_key_fingerprint: str

    def __post_init__(self) -> None:
        identities = (
            self.service_id,
            self.development_environment_id,
            self.production_environment_id,
            self.development_server_id,
            self.production_server_id,
        )
        if any(not isinstance(value, UUID) for value in identities):
            raise DomainError("Hosting blueprint resource identities are invalid.")
        if self.development_environment_id == self.production_environment_id:
            raise DomainError("Development and production environments must be distinct.")
        if self.development_server_id == self.production_server_id:
            raise DomainError("Development and production servers must be distinct.")
        if any(
            not isinstance(value, str) or not _SSH_FINGERPRINT.fullmatch(value)
            for value in (
                self.development_host_key_fingerprint,
                self.production_host_key_fingerprint,
            )
        ):
            raise DomainError("Hosting server SSH host-key fingerprints are invalid.")
        development = _domain(self.development_domain)
        production = _domain(self.production_domain)
        if development == production:
            raise DomainError("Development and production domains must be distinct.")
        object.__setattr__(self, "development_domain", development)
        object.__setattr__(self, "production_domain", production)


def _domain(value: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise DomainError("Hosting domain name is invalid.")
    normalized = value.lower()
    try:
        ipaddress.ip_address(normalized)
    except ValueError:
        pass
    else:
        raise DomainError("Hosting domains must use DNS names, not IP addresses.")
    if (
        len(normalized) > 253
        or normalized.endswith(".")
        or "." not in normalized
        or normalized == "localhost"
        or normalized.endswith((".localhost", ".local", ".localdomain", ".internal"))
        or any(not _DOMAIN_LABEL.fullmatch(label) for label in normalized.split("."))
    ):
        raise DomainError("Hosting domain name must be a valid public DNS name.")
    return normalized
