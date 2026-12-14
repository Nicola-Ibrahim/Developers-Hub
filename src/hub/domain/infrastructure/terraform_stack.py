"""Approved customer-owned Terraform stacks and their plan/apply lifecycle."""

import ipaddress
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from hub.domain.errors import DomainError

_AWS_ROLE_ARN = re.compile(r"arn:aws:iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]{1,512}\Z")
_AWS_REGION = re.compile(r"[a-z]{2}(?:-gov)?-[a-z]+-[0-9]\Z")
_S3_BUCKET = re.compile(r"(?=.{3,63}\Z)(?!xn--)(?!.*\.\.)[a-z0-9][a-z0-9.-]*[a-z0-9]\Z")
_S3_KEY_PREFIX = re.compile(r"[a-zA-Z0-9!_.*'()/=-]+(?:/[a-zA-Z0-9!_.*'()/=-]+)*\Z")
_STACK_NAME = re.compile(r"[a-z][a-z0-9-]{1,38}\Z")
_PLAN_KEY = re.compile(r"[a-zA-Z0-9!_.*'()/=-]+(?:/[a-zA-Z0-9!_.*'()/=-]+)*\Z")
_AWS_INSTANCE_TYPES = frozenset({"t3.small", "t3.medium", "t3.large", "t4g.small", "t4g.medium"})


def _aware(value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise DomainError("Terraform lifecycle times must be timezone-aware.")


class AwsConnectionStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    DISCONNECTED = "disconnected"


@dataclass(frozen=True, slots=True)
class AwsCustomerConnection:
    """Organization-owned AWS role and customer-owned S3 state backend reference."""

    id: UUID
    organization_id: UUID
    role_arn: str
    external_id: str
    region: str
    state_bucket: str
    state_key_prefix: str
    status: AwsConnectionStatus
    created_at: datetime
    verified_at: datetime | None = None
    verified_account_id: str | None = None
    version: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or not isinstance(self.organization_id, UUID):
            raise DomainError("AWS connection identity is invalid.")
        if not isinstance(self.role_arn, str) or not _AWS_ROLE_ARN.fullmatch(self.role_arn):
            raise DomainError("AWS connection must use a customer IAM role ARN.")
        if not isinstance(self.external_id, str) or not 16 <= len(self.external_id) <= 128:
            raise DomainError("AWS role external ID is invalid.")
        if not _AWS_REGION.fullmatch(self.region):
            raise DomainError("AWS region is invalid.")
        if not _S3_BUCKET.fullmatch(self.state_bucket) or "." in self.state_bucket:
            raise DomainError("Terraform state bucket name is invalid.")
        if not _S3_KEY_PREFIX.fullmatch(self.state_key_prefix) or self.state_key_prefix.startswith(
            "/"
        ):
            raise DomainError("Terraform state key prefix is invalid.")
        if any(part in {".", ".."} for part in self.state_key_prefix.split("/")):
            raise DomainError("Terraform state key prefix contains an invalid path segment.")
        if not isinstance(self.status, AwsConnectionStatus):
            raise DomainError("AWS connection status is invalid.")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 0:
            raise DomainError("AWS connection version is invalid.")
        _aware(self.created_at)
        if self.verified_at is not None:
            _aware(self.verified_at)
        if self.verified_account_id is not None and not re.fullmatch(
            r"[0-9]{12}", self.verified_account_id
        ):
            raise DomainError("Verified AWS account identity is invalid.")
        if (self.status is AwsConnectionStatus.VERIFIED) != (
            self.verified_at is not None and self.verified_account_id is not None
        ):
            raise DomainError("AWS connection verification state is inconsistent.")
        if self.verified_at is not None and (
            self.verified_at < self.created_at
            or self.verified_account_id != self.role_arn.split(":")[4]
        ):
            raise DomainError("Verified AWS account facts do not match the connection.")
        if self.status is AwsConnectionStatus.DISCONNECTED and self.version < 1:
            raise DomainError("Disconnected AWS connections require a persisted transition.")

    @classmethod
    def register(
        cls,
        *,
        connection_id: UUID,
        organization_id: UUID,
        role_arn: str,
        external_id: str,
        region: str,
        state_bucket: str,
        state_key_prefix: str,
        now: datetime,
    ) -> "AwsCustomerConnection":
        _aware(now)
        return cls(
            id=connection_id,
            organization_id=organization_id,
            role_arn=role_arn,
            external_id=external_id,
            region=region,
            state_bucket=state_bucket,
            state_key_prefix=state_key_prefix.strip("/"),
            status=AwsConnectionStatus.UNVERIFIED,
            created_at=now,
        )

    def verify(self, *, account_id: str, now: datetime) -> "AwsCustomerConnection":
        if self.status is AwsConnectionStatus.DISCONNECTED:
            raise DomainError("A disconnected AWS connection cannot be verified.")
        if not re.fullmatch(r"[0-9]{12}", account_id) or account_id != self.role_arn.split(":")[4]:
            raise DomainError("AWS role belongs to a different customer account.")
        _aware(now)
        if now < self.created_at:
            raise DomainError("AWS connection cannot be verified before registration.")
        return replace(
            self,
            status=AwsConnectionStatus.VERIFIED,
            verified_at=now,
            verified_account_id=account_id,
            version=self.version + 1,
        )

    def disconnect(self) -> "AwsCustomerConnection":
        if self.status is AwsConnectionStatus.DISCONNECTED:
            return self
        return replace(
            self,
            status=AwsConnectionStatus.DISCONNECTED,
            verified_at=None,
            verified_account_id=None,
            version=self.version + 1,
        )


@dataclass(frozen=True, slots=True)
class AwsVpsStackConfiguration:
    """Narrow inputs for the versioned AWS FastAPI VPS blueprint."""

    ssh_public_key: str
    management_cidr: str
    network_cidr: str = "10.240.0.0/16"
    instance_type: str = "t3.medium"
    database_storage_gib: int = 100

    def __post_init__(self) -> None:
        if (
            not isinstance(self.ssh_public_key, str)
            or not self.ssh_public_key.startswith(("ssh-ed25519 ", "ssh-rsa ", "ecdsa-sha2-"))
            or len(self.ssh_public_key) > 16_384
            or "\n" in self.ssh_public_key
        ):
            raise DomainError("A valid SSH public key is required for customer access.")
        try:
            network = ipaddress.ip_network(self.management_cidr, strict=True)
        except ValueError as error:
            raise DomainError("AWS management CIDR must be a valid network.") from error
        if (
            network.version != 4
            or network.prefixlen < 16
            or self.management_cidr
            in {
                "0.0.0.0/0",
                "0.0.0.0/1",
            }
            or not network.is_global
        ):
            raise DomainError("AWS management ingress must be a restricted IPv4 network.")
        try:
            vpc_network = ipaddress.IPv4Network(self.network_cidr, strict=True)
        except ValueError as error:
            raise DomainError("AWS VPC CIDR must be a valid network.") from error
        rfc1918_networks: tuple[ipaddress.IPv4Network, ...] = (
            ipaddress.IPv4Network("10.0.0.0/8"),
            ipaddress.IPv4Network("172.16.0.0/12"),
            ipaddress.IPv4Network("192.168.0.0/16"),
        )
        if not 16 <= vpc_network.prefixlen <= 20 or not any(
            vpc_network.subnet_of(allowed) for allowed in rfc1918_networks
        ):
            raise DomainError("AWS VPC CIDR must be a private IPv4 network between /16 and /20.")
        if self.instance_type not in _AWS_INSTANCE_TYPES:
            raise DomainError("AWS VPS instance type is outside the supported allowlist.")
        if (
            isinstance(self.database_storage_gib, bool)
            or not isinstance(self.database_storage_gib, int)
            or not 20 <= self.database_storage_gib <= 1000
        ):
            raise DomainError("AWS database storage must be between 20 and 1000 GiB.")


class TerraformStackStatus(StrEnum):
    READY = "ready"
    APPLYING = "applying"
    FAILED = "failed"
    DISCONNECTED = "disconnected"


@dataclass(frozen=True, slots=True)
class TerraformStack:
    id: UUID
    organization_id: UUID
    connection_id: UUID
    name: str
    blueprint: str
    blueprint_version: str
    configuration: AwsVpsStackConfiguration
    status: TerraformStackStatus
    revision: int
    created_at: datetime
    updated_at: datetime
    version: int = 1
    active_run_id: UUID | None = None

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, UUID)
            for value in (self.id, self.organization_id, self.connection_id)
        ):
            raise DomainError("Terraform stack identity is invalid.")
        if not isinstance(self.name, str) or not _STACK_NAME.fullmatch(self.name):
            raise DomainError("Terraform stack name must be a lowercase DNS label.")
        if self.blueprint != "aws-fastapi-vps-postgresql" or self.blueprint_version != "1.0.0":
            raise DomainError("Terraform stack blueprint is unsupported.")
        if not isinstance(self.configuration, AwsVpsStackConfiguration):
            raise DomainError("Terraform stack configuration is invalid.")
        if not isinstance(self.status, TerraformStackStatus):
            raise DomainError("Terraform stack status is invalid.")
        if (
            isinstance(self.revision, bool)
            or not isinstance(self.revision, int)
            or self.revision < 1
        ):
            raise DomainError("Terraform stack revision is invalid.")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise DomainError("Terraform stack version is invalid.")
        if self.active_run_id is not None and not isinstance(self.active_run_id, UUID):
            raise DomainError("Terraform stack active run identity is invalid.")
        _aware(self.created_at)
        _aware(self.updated_at)
        if self.updated_at < self.created_at:
            raise DomainError("Terraform stack update time precedes creation.")
        if (self.status is TerraformStackStatus.APPLYING) != (self.active_run_id is not None):
            raise DomainError("Terraform stack active run state is inconsistent.")

    @classmethod
    def create(
        cls,
        *,
        stack_id: UUID,
        organization_id: UUID,
        connection: AwsCustomerConnection,
        name: str,
        configuration: AwsVpsStackConfiguration,
        now: datetime,
    ) -> "TerraformStack":
        if connection.organization_id != organization_id:
            raise DomainError("AWS connection belongs to another organization.")
        if connection.status is not AwsConnectionStatus.VERIFIED:
            raise DomainError("Verify the AWS connection before creating a stack.")
        _aware(now)
        return cls(
            id=stack_id,
            organization_id=organization_id,
            connection_id=connection.id,
            name=name,
            blueprint="aws-fastapi-vps-postgresql",
            blueprint_version="1.0.0",
            configuration=configuration,
            status=TerraformStackStatus.READY,
            revision=1,
            created_at=now,
            updated_at=now,
            version=1,
        )

    def require_connection(self, connection: AwsCustomerConnection) -> None:
        if (
            connection.id != self.connection_id
            or connection.organization_id != self.organization_id
            or connection.status is not AwsConnectionStatus.VERIFIED
        ):
            raise DomainError("Terraform stack AWS connection is unavailable or unverified.")

    def begin_apply(
        self, *, run_id: UUID, connection: AwsCustomerConnection, now: datetime
    ) -> "TerraformStack":
        self.require_connection(connection)
        if self.status is TerraformStackStatus.DISCONNECTED:
            raise DomainError("A disconnected Terraform stack cannot be applied.")
        if self.active_run_id is not None or not isinstance(run_id, UUID):
            raise DomainError("Terraform stack already has an active run.")
        _aware(now)
        return replace(
            self,
            status=TerraformStackStatus.APPLYING,
            active_run_id=run_id,
            updated_at=now,
            version=self.version + 1,
        )

    def finish_apply(self, *, run_id: UUID, succeeded: bool, now: datetime) -> "TerraformStack":
        if self.status is not TerraformStackStatus.APPLYING or self.active_run_id != run_id:
            raise DomainError("Terraform apply does not own the active stack run.")
        _aware(now)
        return replace(
            self,
            status=TerraformStackStatus.READY if succeeded else TerraformStackStatus.FAILED,
            active_run_id=None,
            updated_at=now,
            version=self.version + 1,
        )

    def disconnect(self, *, now: datetime) -> "TerraformStack":
        if self.status is TerraformStackStatus.DISCONNECTED:
            return self
        if self.active_run_id is not None:
            raise DomainError("A Terraform stack cannot disconnect during an active run.")
        _aware(now)
        return replace(
            self,
            status=TerraformStackStatus.DISCONNECTED,
            updated_at=now,
            version=self.version + 1,
        )


class TerraformRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PLANNED = "planned"
    APPROVED = "approved"
    APPLYING = "applying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    STALE = "stale"


class TerraformRunStage(StrEnum):
    PLAN = "plan"
    APPLY = "apply"


@dataclass(frozen=True, slots=True)
class TerraformRun:
    id: UUID
    organization_id: UUID
    stack_id: UUID
    stack_revision: int
    status: TerraformRunStatus
    attempts: int
    created_at: datetime
    updated_at: datetime
    deadline_at: datetime
    dispatch_generation: int = 0
    claim_token: UUID | None = None
    claim_expires_at: datetime | None = None
    plan_digest: str | None = None
    plan_storage_key: str | None = None
    plan_summary: tuple[str, ...] | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    outputs: dict[str, str] | None = None
    completed_at: datetime | None = None
    error_code: str | None = None

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, UUID) for value in (self.id, self.organization_id, self.stack_id)
        ):
            raise DomainError("Terraform run identity is invalid.")
        if not isinstance(self.status, TerraformRunStatus):
            raise DomainError("Terraform run status is invalid.")
        if (
            isinstance(self.stack_revision, bool)
            or not isinstance(self.stack_revision, int)
            or self.stack_revision < 1
        ):
            raise DomainError("Terraform run stack revision is invalid.")
        if (
            isinstance(self.attempts, bool)
            or not isinstance(self.attempts, int)
            or not 0 <= self.attempts <= 5
        ):
            raise DomainError("Terraform run attempt count is invalid.")
        if (
            isinstance(self.dispatch_generation, bool)
            or not isinstance(self.dispatch_generation, int)
            or self.dispatch_generation < 0
        ):
            raise DomainError("Terraform run dispatch generation is invalid.")
        for value in (self.created_at, self.updated_at, self.deadline_at):
            _aware(value)
        if self.deadline_at <= self.created_at or self.updated_at < self.created_at:
            raise DomainError("Terraform run time range is invalid.")
        if self.claim_token is not None and not isinstance(self.claim_token, UUID):
            raise DomainError("Terraform run claim token is invalid.")
        if self.claim_expires_at is not None:
            _aware(self.claim_expires_at)
        if (self.claim_token is None) != (self.claim_expires_at is None):
            raise DomainError("Terraform run claim state is incomplete.")
        claimed = self.status in {TerraformRunStatus.RUNNING, TerraformRunStatus.APPLYING}
        if claimed != (self.claim_token is not None):
            raise DomainError("Terraform run claim state is inconsistent.")
        if self.plan_digest is not None and not re.fullmatch(r"[a-f0-9]{64}", self.plan_digest):
            raise DomainError("Terraform plan digest is invalid.")
        if (self.plan_digest is None) != (self.plan_storage_key is None):
            raise DomainError("Terraform plan artifact state is incomplete.")
        if self.plan_storage_key is not None and not _PLAN_KEY.fullmatch(self.plan_storage_key):
            raise DomainError("Terraform plan storage reference is invalid.")
        if self.status in {TerraformRunStatus.PLANNED, TerraformRunStatus.APPROVED} and (
            self.plan_digest is None or self.plan_summary is None
        ):
            raise DomainError("A planned Terraform run requires its protected plan artifact.")
        if self.plan_summary is not None and (
            len(self.plan_summary) > 500
            or any(not isinstance(line, str) or len(line) > 500 for line in self.plan_summary)
        ):
            raise DomainError("Terraform plan summary exceeds supported bounds.")
        if (self.approved_by is None) != (self.approved_at is None):
            raise DomainError("Terraform plan approval state is incomplete.")
        if self.status is TerraformRunStatus.APPROVED and self.approved_by is None:
            raise DomainError("An approved Terraform plan requires an approver.")
        if self.status in {
            TerraformRunStatus.APPLYING,
            TerraformRunStatus.SUCCEEDED,
        } and (self.plan_digest is None or self.approved_by is None):
            raise DomainError("Terraform apply states require an approved plan.")
        if self.approved_at is not None:
            _aware(self.approved_at)
        terminal = self.status in {
            TerraformRunStatus.SUCCEEDED,
            TerraformRunStatus.FAILED,
            TerraformRunStatus.STALE,
        }
        if terminal != (self.completed_at is not None):
            raise DomainError("Terraform run completion state is inconsistent.")
        if self.completed_at is not None:
            _aware(self.completed_at)
        if self.error_code is not None and not re.fullmatch(
            r"[a-z][a-z0-9_]{0,79}", self.error_code
        ):
            raise DomainError("Terraform run error code is invalid.")
        if (self.status is TerraformRunStatus.FAILED) != (self.error_code is not None):
            raise DomainError("Terraform run failure state is inconsistent.")
        if self.outputs is not None:
            allowed_outputs = {
                "vpc_id",
                "instance_id",
                "public_ip",
                "database_endpoint",
                "database_secret_arn",
            }
            if not self.outputs or any(
                key not in allowed_outputs or not isinstance(value, str) or len(value) > 1024
                for key, value in self.outputs.items()
            ):
                raise DomainError("Terraform outputs are invalid.")
        if (self.status is TerraformRunStatus.SUCCEEDED) != (self.outputs is not None):
            raise DomainError("Terraform run output state is inconsistent.")

    @classmethod
    def request_plan(cls, *, run_id: UUID, stack: TerraformStack, now: datetime) -> "TerraformRun":
        _aware(now)
        if stack.status in {TerraformStackStatus.APPLYING, TerraformStackStatus.DISCONNECTED}:
            raise DomainError("Terraform stack cannot be planned in its current state.")
        return cls(
            id=run_id,
            organization_id=stack.organization_id,
            stack_id=stack.id,
            stack_revision=stack.revision,
            status=TerraformRunStatus.PENDING,
            attempts=0,
            created_at=now,
            updated_at=now,
            deadline_at=now + timedelta(hours=2),
        )

    def claim(self, *, token: UUID, now: datetime, duration: timedelta) -> "TerraformRun":
        _aware(now)
        if (
            self.status is not TerraformRunStatus.PENDING
            or self.deadline_at <= now
            or duration <= timedelta(0)
        ):
            raise DomainError("Terraform run is not eligible to execute.")
        return replace(
            self,
            status=TerraformRunStatus.RUNNING,
            attempts=self.attempts + 1,
            claim_token=token,
            claim_expires_at=now + duration,
            updated_at=now,
        )

    def persist_plan(
        self,
        *,
        token: UUID,
        storage_key: str,
        plan_digest: str,
        summary: tuple[str, ...],
        now: datetime,
    ) -> "TerraformRun":
        self._require_claim(token, now, TerraformRunStatus.RUNNING)
        if not _PLAN_KEY.fullmatch(storage_key) or not re.fullmatch(r"[a-f0-9]{64}", plan_digest):
            raise DomainError("Terraform plan artifact reference is invalid.")
        if (
            not isinstance(summary, tuple)
            or len(summary) > 500
            or any(not isinstance(line, str) or len(line) > 500 for line in summary)
        ):
            raise DomainError("Terraform plan summary is invalid.")
        return replace(
            self,
            status=TerraformRunStatus.PLANNED,
            claim_token=None,
            claim_expires_at=None,
            plan_digest=plan_digest,
            plan_storage_key=storage_key,
            plan_summary=summary,
            updated_at=now,
        )

    def approve(self, *, actor_id: UUID, expected_digest: str, now: datetime) -> "TerraformRun":
        _aware(now)
        if (
            self.status is TerraformRunStatus.APPROVED
            and self.plan_digest == expected_digest
            and self.approved_by == actor_id
            and self.deadline_at > now
        ):
            return self
        if (
            self.status is not TerraformRunStatus.PLANNED
            or self.plan_digest != expected_digest
            or self.deadline_at <= now
            or not isinstance(actor_id, UUID)
        ):
            raise DomainError("Terraform plan is no longer available for approval.")
        return replace(
            self,
            status=TerraformRunStatus.APPROVED,
            approved_by=actor_id,
            approved_at=now,
            updated_at=now,
        )

    def begin_apply(self, *, token: UUID, now: datetime, duration: timedelta) -> "TerraformRun":
        _aware(now)
        if (
            self.status is not TerraformRunStatus.APPROVED
            or self.deadline_at <= now
            or duration <= timedelta(0)
        ):
            raise DomainError("Only a current approved Terraform plan can be applied.")
        return replace(
            self,
            status=TerraformRunStatus.APPLYING,
            claim_token=token,
            claim_expires_at=now + duration,
            attempts=self.attempts + 1,
            updated_at=now,
        )

    def succeed(self, *, token: UUID, outputs: dict[str, str], now: datetime) -> "TerraformRun":
        self._require_claim(token, now, TerraformRunStatus.APPLYING)
        allowed_outputs = {
            "vpc_id",
            "instance_id",
            "public_ip",
            "database_endpoint",
            "database_secret_arn",
        }
        if not outputs or any(
            key not in allowed_outputs or not isinstance(value, str) or len(value) > 1024
            for key, value in outputs.items()
        ):
            raise DomainError("Terraform outputs are invalid.")
        return replace(
            self,
            status=TerraformRunStatus.SUCCEEDED,
            claim_token=None,
            claim_expires_at=None,
            outputs=dict(outputs),
            updated_at=now,
            completed_at=now,
        )

    def fail(self, *, token: UUID, error_code: str, now: datetime) -> "TerraformRun":
        _aware(now)
        if self.claim_token != token or self.status not in {
            TerraformRunStatus.RUNNING,
            TerraformRunStatus.APPLYING,
        }:
            raise DomainError("Terraform failure does not own the active run.")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", error_code):
            raise DomainError("Terraform run error code is invalid.")
        return replace(
            self,
            status=TerraformRunStatus.FAILED,
            claim_token=None,
            claim_expires_at=None,
            error_code=error_code,
            updated_at=now,
            completed_at=now,
        )

    def stale(self, *, now: datetime) -> "TerraformRun":
        _aware(now)
        if self.status not in {
            TerraformRunStatus.PENDING,
            TerraformRunStatus.PLANNED,
            TerraformRunStatus.APPROVED,
        }:
            raise DomainError("An executing Terraform run cannot be marked stale.")
        return replace(
            self,
            status=TerraformRunStatus.STALE,
            updated_at=now,
            completed_at=now,
            plan_storage_key=None,
            plan_digest=None,
            plan_summary=None,
            approved_by=None,
            approved_at=None,
        )

    def rearm_dispatch(self, *, now: datetime) -> "TerraformRun":
        _aware(now)
        if self.status not in {TerraformRunStatus.PENDING, TerraformRunStatus.APPROVED}:
            raise DomainError("Only queued Terraform stages can be redispatched.")
        if self.deadline_at <= now:
            raise DomainError("An expired Terraform run cannot be redispatched.")
        return replace(
            self,
            dispatch_generation=self.dispatch_generation + 1,
            updated_at=now,
        )

    def _require_claim(self, token: UUID, now: datetime, state: TerraformRunStatus) -> None:
        _aware(now)
        if (
            self.status is not state
            or self.claim_token != token
            or self.claim_expires_at is None
            or self.claim_expires_at <= now
        ):
            raise DomainError("Terraform operation claim is missing or expired.")
