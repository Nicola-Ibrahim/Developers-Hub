"""Persistence mapping for customer-owned VPS targets."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.infrastructure import (
    AwsCustomerConnectionRepository,
    CustomerVpsRepository,
    ServerConfigurationRepository,
    ServerVerificationRepository,
    TerraformRunRepository,
    TerraformStackRepository,
)
from hub.domain.infrastructure.server import (
    CustomerServerStatus,
    CustomerVps,
    VpsInspection,
)
from hub.domain.infrastructure.server_configuration import (
    ServerConfigurationOperation,
    ServerConfigurationStatus,
)
from hub.domain.infrastructure.server_verification import (
    ServerVerificationOperation,
    ServerVerificationStatus,
)
from hub.domain.infrastructure.terraform_stack import (
    AwsConnectionStatus,
    AwsCustomerConnection,
    AwsVpsStackConfiguration,
    TerraformRun,
    TerraformRunStatus,
    TerraformStack,
    TerraformStackStatus,
)
from hub.infra.persistence.models.infrastructure import (
    AwsCustomerConnectionRow,
    CustomerVpsRow,
    ServerConfigurationOperationRow,
    ServerVerificationOperationRow,
    TerraformRunRow,
    TerraformStackRow,
)


class SQLAlchemyCustomerVpsRepository(CustomerVpsRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def current_time(self) -> datetime:
        return datetime.now(UTC)

    async def add(
        self,
        server: CustomerVps,
        *,
        credential_ciphertext: bytes,
        credential_key_id: str,
    ) -> bool:
        result = await self._session.execute(
            insert(CustomerVpsRow)
            .values(
                id=server.id,
                organization_id=server.organization_id,
                name=server.name,
                hostname=server.hostname,
                port=server.port,
                username=server.username,
                host_key_fingerprint=server.host_key_fingerprint,
                status=server.status.value,
                version=server.version,
                created_at=server.created_at,
                verified_at=server.verified_at,
                inspection=_inspection_dict(server.inspection),
                credential_ciphertext=credential_ciphertext,
                credential_key_id=credential_key_id,
            )
            .on_conflict_do_nothing(constraint="uq_customer_vps_name")
            .returning(CustomerVpsRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get(self, *, organization_id: UUID, server_id: UUID) -> CustomerVps | None:
        row = await self._session.scalar(
            select(CustomerVpsRow).where(
                CustomerVpsRow.organization_id == organization_id,
                CustomerVpsRow.id == server_id,
            )
        )
        return None if row is None else _server(row)

    async def get_for_update(
        self, *, organization_id: UUID, server_id: UUID
    ) -> tuple[CustomerVps, bytes | None, str | None] | None:
        row = await self._session.scalar(
            select(CustomerVpsRow)
            .where(
                CustomerVpsRow.organization_id == organization_id,
                CustomerVpsRow.id == server_id,
            )
            .with_for_update()
        )
        if row is None:
            return None
        return _server(row), row.credential_ciphertext, row.credential_key_id

    async def list(self, *, organization_id: UUID) -> tuple[CustomerVps, ...]:
        rows = await self._session.scalars(
            select(CustomerVpsRow)
            .where(CustomerVpsRow.organization_id == organization_id)
            .order_by(CustomerVpsRow.created_at, CustomerVpsRow.id)
        )
        return tuple(_server(row) for row in rows)

    async def save(self, server: CustomerVps, *, expected_version: int) -> bool:
        result = await self._session.execute(
            update(CustomerVpsRow)
            .where(
                CustomerVpsRow.id == server.id,
                CustomerVpsRow.organization_id == server.organization_id,
                CustomerVpsRow.version == expected_version,
                CustomerVpsRow.status != CustomerServerStatus.DISCONNECTED.value,
            )
            .values(
                status=server.status.value,
                version=server.version,
                verified_at=server.verified_at,
                inspection=_inspection_dict(server.inspection),
            )
            .returning(CustomerVpsRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def disconnect(self, server: CustomerVps, *, expected_version: int) -> bool:
        result = await self._session.execute(
            update(CustomerVpsRow)
            .where(
                CustomerVpsRow.id == server.id,
                CustomerVpsRow.organization_id == server.organization_id,
                CustomerVpsRow.version == expected_version,
            )
            .values(
                status=CustomerServerStatus.DISCONNECTED.value,
                version=server.version,
                inspection=None,
                credential_ciphertext=None,
                credential_key_id=None,
                deployment_credential_ciphertext=None,
                deployment_credential_key_id=None,
            )
            .returning(CustomerVpsRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def save_deployment_credential(
        self,
        server: CustomerVps,
        *,
        ciphertext: bytes,
        key_id: str,
        expected_version: int,
    ) -> bool:
        result = await self._session.execute(
            update(CustomerVpsRow)
            .where(
                CustomerVpsRow.id == server.id,
                CustomerVpsRow.organization_id == server.organization_id,
                CustomerVpsRow.version == expected_version,
                CustomerVpsRow.status == CustomerServerStatus.VERIFIED.value,
            )
            .values(
                version=server.version,
                deployment_credential_ciphertext=ciphertext,
                deployment_credential_key_id=key_id,
            )
            .returning(CustomerVpsRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get_deployment_credential(
        self, *, organization_id: UUID, server_id: UUID
    ) -> tuple[bytes | None, str | None]:
        row = await self._session.execute(
            select(
                CustomerVpsRow.deployment_credential_ciphertext,
                CustomerVpsRow.deployment_credential_key_id,
            ).where(
                CustomerVpsRow.organization_id == organization_id,
                CustomerVpsRow.id == server_id,
                CustomerVpsRow.status == CustomerServerStatus.VERIFIED.value,
            )
        )
        credential = row.one_or_none()
        return (None, None) if credential is None else (credential[0], credential[1])


def _inspection_dict(inspection: VpsInspection | None) -> dict[str, object] | None:
    return None if inspection is None else asdict(inspection)


def _server(row: CustomerVpsRow) -> CustomerVps:
    raw_inspection = row.inspection
    inspection = (
        None if raw_inspection is None else VpsInspection(**cast(dict[str, Any], raw_inspection))
    )
    return CustomerVps(
        id=row.id,
        organization_id=row.organization_id,
        name=row.name,
        hostname=row.hostname,
        port=row.port,
        username=row.username,
        host_key_fingerprint=row.host_key_fingerprint,
        status=CustomerServerStatus(row.status),
        version=row.version,
        created_at=row.created_at,
        verified_at=row.verified_at,
        inspection=inspection,
    )


class SQLAlchemyAwsCustomerConnectionRepository(AwsCustomerConnectionRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def current_time(self) -> datetime:
        return datetime.now(UTC)

    async def add(self, connection: AwsCustomerConnection) -> bool:
        result = await self._session.execute(
            insert(AwsCustomerConnectionRow)
            .values(
                id=connection.id,
                organization_id=connection.organization_id,
                role_arn=connection.role_arn,
                external_id=connection.external_id,
                region=connection.region,
                state_bucket=connection.state_bucket,
                state_key_prefix=connection.state_key_prefix,
                status=connection.status.value,
                version=connection.version,
                created_at=connection.created_at,
                verified_at=connection.verified_at,
                verified_account_id=connection.verified_account_id,
            )
            .on_conflict_do_nothing()
            .returning(AwsCustomerConnectionRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get(
        self, *, organization_id: UUID, connection_id: UUID
    ) -> AwsCustomerConnection | None:
        row = await self._session.scalar(
            select(AwsCustomerConnectionRow).where(
                AwsCustomerConnectionRow.organization_id == organization_id,
                AwsCustomerConnectionRow.id == connection_id,
            )
        )
        return None if row is None else _aws_connection(row)

    async def get_for_update(
        self, *, organization_id: UUID, connection_id: UUID
    ) -> AwsCustomerConnection | None:
        row = await self._session.scalar(
            select(AwsCustomerConnectionRow)
            .where(
                AwsCustomerConnectionRow.organization_id == organization_id,
                AwsCustomerConnectionRow.id == connection_id,
            )
            .with_for_update()
        )
        return None if row is None else _aws_connection(row)

    async def save(self, connection: AwsCustomerConnection, *, expected_version: int) -> bool:
        result = await self._session.execute(
            update(AwsCustomerConnectionRow)
            .where(
                AwsCustomerConnectionRow.id == connection.id,
                AwsCustomerConnectionRow.organization_id == connection.organization_id,
                AwsCustomerConnectionRow.version == expected_version,
            )
            .values(
                status=connection.status.value,
                version=connection.version,
                verified_at=connection.verified_at,
                verified_account_id=connection.verified_account_id,
            )
            .returning(AwsCustomerConnectionRow.id)
        )
        return result.scalar_one_or_none() is not None


def _aws_connection(row: AwsCustomerConnectionRow) -> AwsCustomerConnection:
    return AwsCustomerConnection(
        id=row.id,
        organization_id=row.organization_id,
        role_arn=row.role_arn,
        external_id=row.external_id,
        region=row.region,
        state_bucket=row.state_bucket,
        state_key_prefix=row.state_key_prefix,
        status=AwsConnectionStatus(row.status),
        version=row.version,
        created_at=row.created_at,
        verified_at=row.verified_at,
        verified_account_id=row.verified_account_id,
    )


class SQLAlchemyTerraformStackRepository(TerraformStackRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def current_time(self) -> datetime:
        return datetime.now(UTC)

    async def add(self, stack: TerraformStack) -> bool:
        result = await self._session.execute(
            insert(TerraformStackRow)
            .values(**_stack_values(stack))
            .on_conflict_do_nothing(constraint="uq_terraform_stack_name")
            .returning(TerraformStackRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get(self, *, organization_id: UUID, stack_id: UUID) -> TerraformStack | None:
        row = await self._session.scalar(
            select(TerraformStackRow).where(
                TerraformStackRow.organization_id == organization_id,
                TerraformStackRow.id == stack_id,
            )
        )
        return None if row is None else _terraform_stack(row)

    async def get_for_update(
        self, *, organization_id: UUID, stack_id: UUID
    ) -> TerraformStack | None:
        row = await self._session.scalar(
            select(TerraformStackRow)
            .where(
                TerraformStackRow.organization_id == organization_id,
                TerraformStackRow.id == stack_id,
            )
            .with_for_update()
        )
        return None if row is None else _terraform_stack(row)

    async def list(self, *, organization_id: UUID) -> tuple[TerraformStack, ...]:
        rows = await self._session.scalars(
            select(TerraformStackRow)
            .where(TerraformStackRow.organization_id == organization_id)
            .order_by(TerraformStackRow.created_at, TerraformStackRow.id)
        )
        return tuple(_terraform_stack(row) for row in rows)

    async def save(self, stack: TerraformStack, *, expected_version: int) -> bool:
        result = await self._session.execute(
            update(TerraformStackRow)
            .where(
                TerraformStackRow.id == stack.id,
                TerraformStackRow.organization_id == stack.organization_id,
                TerraformStackRow.version == expected_version,
            )
            .values(
                status=stack.status.value,
                version=stack.version,
                active_run_id=stack.active_run_id,
                updated_at=stack.updated_at,
            )
            .returning(TerraformStackRow.id)
        )
        return result.scalar_one_or_none() is not None


def _stack_values(stack: TerraformStack) -> dict[str, object]:
    return {
        "id": stack.id,
        "organization_id": stack.organization_id,
        "connection_id": stack.connection_id,
        "name": stack.name,
        "blueprint": stack.blueprint,
        "blueprint_version": stack.blueprint_version,
        "configuration": asdict(stack.configuration),
        "status": stack.status.value,
        "revision": stack.revision,
        "version": stack.version,
        "active_run_id": stack.active_run_id,
        "created_at": stack.created_at,
        "updated_at": stack.updated_at,
    }


def _terraform_stack(row: TerraformStackRow) -> TerraformStack:
    raw_configuration = row.configuration
    return TerraformStack(
        id=row.id,
        organization_id=row.organization_id,
        connection_id=row.connection_id,
        name=row.name,
        blueprint=row.blueprint,
        blueprint_version=row.blueprint_version,
        configuration=AwsVpsStackConfiguration(
            ssh_public_key=cast(str, raw_configuration["ssh_public_key"]),
            management_cidr=cast(str, raw_configuration["management_cidr"]),
            network_cidr=cast(str, raw_configuration["network_cidr"]),
            instance_type=cast(str, raw_configuration["instance_type"]),
            database_storage_gib=cast(int, raw_configuration["database_storage_gib"]),
        ),
        status=TerraformStackStatus(row.status),
        revision=row.revision,
        version=row.version,
        active_run_id=row.active_run_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SQLAlchemyTerraformRunRepository(TerraformRunRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def current_time(self) -> datetime:
        return datetime.now(UTC)

    async def add(self, run: TerraformRun) -> bool:
        result = await self._session.execute(
            insert(TerraformRunRow)
            .values(**_run_values(run))
            .on_conflict_do_nothing()
            .returning(TerraformRunRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get(self, *, organization_id: UUID, run_id: UUID) -> TerraformRun | None:
        row = await self._session.scalar(
            select(TerraformRunRow).where(
                TerraformRunRow.organization_id == organization_id,
                TerraformRunRow.id == run_id,
            )
        )
        return None if row is None else _terraform_run(row)

    async def get_for_update(self, run_id: UUID) -> TerraformRun | None:
        row = await self._session.scalar(
            select(TerraformRunRow).where(TerraformRunRow.id == run_id).with_for_update()
        )
        return None if row is None else _terraform_run(row)

    async def get_active_for_stack(
        self, *, organization_id: UUID, stack_id: UUID
    ) -> TerraformRun | None:
        row = await self._session.scalar(
            select(TerraformRunRow)
            .where(
                TerraformRunRow.organization_id == organization_id,
                TerraformRunRow.stack_id == stack_id,
                TerraformRunRow.status.in_(
                    (
                        TerraformRunStatus.PENDING.value,
                        TerraformRunStatus.RUNNING.value,
                        TerraformRunStatus.PLANNED.value,
                        TerraformRunStatus.APPROVED.value,
                        TerraformRunStatus.APPLYING.value,
                    )
                ),
            )
            .order_by(TerraformRunRow.created_at.desc())
        )
        return None if row is None else _terraform_run(row)

    async def list_for_stack(
        self, *, organization_id: UUID, stack_id: UUID
    ) -> tuple[TerraformRun, ...]:
        rows = await self._session.scalars(
            select(TerraformRunRow)
            .where(
                TerraformRunRow.organization_id == organization_id,
                TerraformRunRow.stack_id == stack_id,
            )
            .order_by(TerraformRunRow.created_at.desc(), TerraformRunRow.id.desc())
        )
        return tuple(_terraform_run(row) for row in rows)

    async def save(self, run: TerraformRun) -> None:
        result = await self._session.execute(
            update(TerraformRunRow)
            .where(TerraformRunRow.id == run.id)
            .values(**_run_values(run, include_identity=False))
            .returning(TerraformRunRow.id)
        )
        if result.scalar_one_or_none() is None:
            raise RuntimeError("Terraform run disappeared while locked")


def _run_values(run: TerraformRun, *, include_identity: bool = True) -> dict[str, object]:
    values: dict[str, object] = {
        "stack_revision": run.stack_revision,
        "status": run.status.value,
        "attempts": run.attempts,
        "dispatch_generation": run.dispatch_generation,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
        "deadline_at": run.deadline_at,
        "claim_token": run.claim_token,
        "claim_expires_at": run.claim_expires_at,
        "plan_digest": run.plan_digest,
        "plan_storage_key": run.plan_storage_key,
        "plan_summary": list(run.plan_summary) if run.plan_summary is not None else None,
        "approved_by": run.approved_by,
        "approved_at": run.approved_at,
        "outputs": run.outputs,
        "completed_at": run.completed_at,
        "error_code": run.error_code,
    }
    if include_identity:
        values.update(
            {"id": run.id, "organization_id": run.organization_id, "stack_id": run.stack_id}
        )
    return values


def _terraform_run(row: TerraformRunRow) -> TerraformRun:
    return TerraformRun(
        id=row.id,
        organization_id=row.organization_id,
        stack_id=row.stack_id,
        stack_revision=row.stack_revision,
        status=TerraformRunStatus(row.status),
        attempts=row.attempts,
        dispatch_generation=row.dispatch_generation,
        created_at=row.created_at,
        updated_at=row.updated_at,
        deadline_at=row.deadline_at,
        claim_token=row.claim_token,
        claim_expires_at=row.claim_expires_at,
        plan_digest=row.plan_digest,
        plan_storage_key=row.plan_storage_key,
        plan_summary=tuple(row.plan_summary) if row.plan_summary is not None else None,
        approved_by=row.approved_by,
        approved_at=row.approved_at,
        outputs=row.outputs,
        completed_at=row.completed_at,
        error_code=row.error_code,
    )


class SQLAlchemyServerVerificationRepository(ServerVerificationRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, operation: ServerVerificationOperation) -> bool:
        result = await self._session.execute(
            insert(ServerVerificationOperationRow)
            .values(**_operation_values(operation))
            .on_conflict_do_nothing(
                index_elements=["organization_id", "server_id"],
                index_where=text("status IN ('pending', 'running')"),
            )
            .returning(ServerVerificationOperationRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get_active(
        self, *, organization_id: UUID, server_id: UUID
    ) -> ServerVerificationOperation | None:
        row = await self._session.scalar(
            select(ServerVerificationOperationRow).where(
                ServerVerificationOperationRow.organization_id == organization_id,
                ServerVerificationOperationRow.server_id == server_id,
                ServerVerificationOperationRow.status.in_(
                    (
                        ServerVerificationStatus.PENDING.value,
                        ServerVerificationStatus.RUNNING.value,
                    )
                ),
            )
        )
        return None if row is None else _operation(row)

    async def get_active_for_update(
        self, *, organization_id: UUID, server_id: UUID
    ) -> ServerVerificationOperation | None:
        row = await self._session.scalar(
            select(ServerVerificationOperationRow)
            .where(
                ServerVerificationOperationRow.organization_id == organization_id,
                ServerVerificationOperationRow.server_id == server_id,
                ServerVerificationOperationRow.status.in_(
                    (ServerVerificationStatus.PENDING.value, ServerVerificationStatus.RUNNING.value)
                ),
            )
            .with_for_update()
        )
        return None if row is None else _operation(row)

    async def get_latest(
        self, *, organization_id: UUID, server_id: UUID
    ) -> ServerVerificationOperation | None:
        row = await self._session.scalar(
            select(ServerVerificationOperationRow)
            .where(
                ServerVerificationOperationRow.organization_id == organization_id,
                ServerVerificationOperationRow.server_id == server_id,
            )
            .order_by(ServerVerificationOperationRow.created_at.desc())
            .limit(1)
        )
        return None if row is None else _operation(row)

    async def get_for_update(self, operation_id: UUID) -> ServerVerificationOperation | None:
        row = await self._session.scalar(
            select(ServerVerificationOperationRow)
            .where(ServerVerificationOperationRow.id == operation_id)
            .with_for_update()
        )
        return None if row is None else _operation(row)

    async def save(self, operation: ServerVerificationOperation) -> None:
        await self._session.execute(
            update(ServerVerificationOperationRow)
            .where(ServerVerificationOperationRow.id == operation.id)
            .values(**_operation_values(operation))
        )


def _operation_values(operation: ServerVerificationOperation) -> dict[str, object]:
    return {
        "id": operation.id,
        "organization_id": operation.organization_id,
        "server_id": operation.server_id,
        "expected_server_version": operation.expected_server_version,
        "status": operation.status.value,
        "attempts": operation.attempts,
        "dispatch_generation": operation.dispatch_generation,
        "created_at": operation.created_at,
        "next_attempt_at": operation.next_attempt_at,
        "deadline_at": operation.deadline_at,
        "claim_token": operation.claim_token,
        "claim_expires_at": operation.claim_expires_at,
        "completed_at": operation.completed_at,
        "error_code": operation.error_code,
    }


def _operation(row: ServerVerificationOperationRow) -> ServerVerificationOperation:
    return ServerVerificationOperation(
        id=row.id,
        organization_id=row.organization_id,
        server_id=row.server_id,
        expected_server_version=row.expected_server_version,
        status=ServerVerificationStatus(row.status),
        attempts=row.attempts,
        dispatch_generation=row.dispatch_generation,
        created_at=row.created_at,
        next_attempt_at=row.next_attempt_at,
        deadline_at=row.deadline_at,
        claim_token=row.claim_token,
        claim_expires_at=row.claim_expires_at,
        completed_at=row.completed_at,
        error_code=row.error_code,
    )


class SQLAlchemyServerConfigurationRepository(ServerConfigurationRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, operation: ServerConfigurationOperation) -> bool:
        result = await self._session.execute(
            insert(ServerConfigurationOperationRow)
            .values(**_configuration_values(operation))
            .on_conflict_do_nothing(
                index_elements=["organization_id", "server_id"],
                index_where=text("status IN ('pending', 'running')"),
            )
            .returning(ServerConfigurationOperationRow.id)
        )
        return result.scalar_one_or_none() is not None

    async def get_active(
        self, *, organization_id: UUID, server_id: UUID
    ) -> ServerConfigurationOperation | None:
        row = await self._session.scalar(
            select(ServerConfigurationOperationRow).where(
                ServerConfigurationOperationRow.organization_id == organization_id,
                ServerConfigurationOperationRow.server_id == server_id,
                ServerConfigurationOperationRow.status.in_(
                    (
                        ServerConfigurationStatus.PENDING.value,
                        ServerConfigurationStatus.RUNNING.value,
                    )
                ),
            )
        )
        return None if row is None else _configuration(row)

    async def get_active_for_update(
        self, *, organization_id: UUID, server_id: UUID
    ) -> ServerConfigurationOperation | None:
        row = await self._session.scalar(
            select(ServerConfigurationOperationRow)
            .where(
                ServerConfigurationOperationRow.organization_id == organization_id,
                ServerConfigurationOperationRow.server_id == server_id,
                ServerConfigurationOperationRow.status.in_(
                    (
                        ServerConfigurationStatus.PENDING.value,
                        ServerConfigurationStatus.RUNNING.value,
                    )
                ),
            )
            .with_for_update()
        )
        return None if row is None else _configuration(row)

    async def get_latest(
        self, *, organization_id: UUID, server_id: UUID
    ) -> ServerConfigurationOperation | None:
        row = await self._session.scalar(
            select(ServerConfigurationOperationRow)
            .where(
                ServerConfigurationOperationRow.organization_id == organization_id,
                ServerConfigurationOperationRow.server_id == server_id,
            )
            .order_by(ServerConfigurationOperationRow.created_at.desc())
            .limit(1)
        )
        return None if row is None else _configuration(row)

    async def get_for_update(self, operation_id: UUID) -> ServerConfigurationOperation | None:
        row = await self._session.scalar(
            select(ServerConfigurationOperationRow)
            .where(ServerConfigurationOperationRow.id == operation_id)
            .with_for_update()
        )
        return None if row is None else _configuration(row)

    async def save(self, operation: ServerConfigurationOperation) -> None:
        await self._session.execute(
            update(ServerConfigurationOperationRow)
            .where(ServerConfigurationOperationRow.id == operation.id)
            .values(**_configuration_values(operation))
        )


def _configuration_values(operation: ServerConfigurationOperation) -> dict[str, object]:
    return {
        "id": operation.id,
        "organization_id": operation.organization_id,
        "server_id": operation.server_id,
        "expected_server_version": operation.expected_server_version,
        "status": operation.status.value,
        "attempts": operation.attempts,
        "dispatch_generation": operation.dispatch_generation,
        "created_at": operation.created_at,
        "next_attempt_at": operation.next_attempt_at,
        "deadline_at": operation.deadline_at,
        "claim_token": operation.claim_token,
        "claim_expires_at": operation.claim_expires_at,
        "completed_at": operation.completed_at,
        "error_code": operation.error_code,
        "deployment_public_key": operation.deployment_public_key,
    }


def _configuration(row: ServerConfigurationOperationRow) -> ServerConfigurationOperation:
    return ServerConfigurationOperation(
        id=row.id,
        organization_id=row.organization_id,
        server_id=row.server_id,
        expected_server_version=row.expected_server_version,
        status=ServerConfigurationStatus(row.status),
        attempts=row.attempts,
        dispatch_generation=row.dispatch_generation,
        created_at=row.created_at,
        next_attempt_at=row.next_attempt_at,
        deadline_at=row.deadline_at,
        claim_token=row.claim_token,
        claim_expires_at=row.claim_expires_at,
        completed_at=row.completed_at,
        error_code=row.error_code,
        deployment_public_key=row.deployment_public_key,
    )
