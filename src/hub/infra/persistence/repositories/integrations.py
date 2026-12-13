"""SQL persistence for project connectors, repositories and local repository roles."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.integrations.get_repository import GetRepositoryReader, GetRepositoryResult
from hub.application.integrations.list_provider_integrations import (
    ListProviderIntegrationsReader,
    ListProviderIntegrationsResult,
    ProviderIntegrationDetails,
)
from hub.application.integrations.list_repositories import (
    ListRepositoriesReader,
    ListRepositoriesResult,
    RepositoryDetails,
)
from hub.application.integrations.list_repository_members import (
    ListRepositoryMembersReader,
    ListRepositoryMembersResult,
    RepositoryMemberResult,
)
from hub.application.interfaces.integrations import (
    IntegrationRepository,
    ProviderCredential,
    ProviderCredentialCipher,
    ProviderCredentialError,
)
from hub.application.shared.errors import ledger_unavailable
from hub.domain.integrations.access import RepositoryAccess
from hub.domain.integrations.integration import Provider, ProviderIntegration
from hub.domain.integrations.repository import Repository, RepositorySlug
from hub.infra.persistence.models.integrations import (
    ProviderIntegrationRow,
    RepositoryAccessRow,
    RepositoryRow,
)
from hub.infra.persistence.models.project import ProjectRow


class SQLAlchemyIntegrationRepository(
    IntegrationRepository,
    GetRepositoryReader,
    ListProviderIntegrationsReader,
    ListRepositoriesReader,
    ListRepositoryMembersReader,
):
    def __init__(self, session: AsyncSession, cipher: ProviderCredentialCipher | None) -> None:
        self.session = session
        self.cipher = cipher

    async def connect_provider(
        self, *, integration: ProviderIntegration, credential: ProviderCredential, now: datetime
    ) -> bool:
        try:
            row = await self.session.scalar(
                select(ProviderIntegrationRow)
                .where(
                    ProviderIntegrationRow.id == integration.id,
                    ProviderIntegrationRow.project_id == integration.project_id,
                )
                .with_for_update()
            )
            cipher = self._required_cipher()
            ciphertext = cipher.encrypt(integration.id, credential)
            if row is None:
                result = await self.session.execute(
                    insert(ProviderIntegrationRow)
                    .values(
                        id=integration.id,
                        project_id=integration.project_id,
                        provider=integration.provider.value,
                        external_account_id=integration.external_account_id,
                        credential_ciphertext=ciphertext,
                        credential_key_id=cipher.key_id,
                        connected_by=integration.connected_by,
                        connected=integration.connected,
                        created_at=now,
                    )
                    .on_conflict_do_nothing()
                )
                return bool(result.rowcount == 1)  # type: ignore[attr-defined]
            if (
                row.connected
                or row.provider != integration.provider.value
                or row.external_account_id != integration.external_account_id
            ):
                return False
            result = await self.session.execute(
                update(ProviderIntegrationRow)
                .where(
                    ProviderIntegrationRow.id == integration.id,
                    ProviderIntegrationRow.project_id == integration.project_id,
                    ProviderIntegrationRow.connected.is_(False),
                    ProviderIntegrationRow.provider == integration.provider.value,
                    ProviderIntegrationRow.external_account_id == integration.external_account_id,
                )
                .values(
                    credential_ciphertext=ciphertext,
                    credential_key_id=cipher.key_id,
                    connected_by=integration.connected_by,
                    connected=integration.connected,
                    created_at=now,
                )
            )
            return bool(result.rowcount == 1)  # type: ignore[attr-defined]
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def disconnect_provider(self, integration: ProviderIntegration) -> bool:
        try:
            result = await self.session.execute(
                update(ProviderIntegrationRow)
                .where(
                    ProviderIntegrationRow.id == integration.id,
                    ProviderIntegrationRow.project_id == integration.project_id,
                    ProviderIntegrationRow.connected.is_(True),
                )
                .values(
                    connected=integration.connected,
                    credential_ciphertext=b"",
                    credential_key_id="",
                )
            )
            return bool(result.rowcount == 1)  # type: ignore[attr-defined]
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_provider_integrations(
        self, *, project_id: UUID
    ) -> ListProviderIntegrationsResult:
        rows = await self.session.scalars(
            select(ProviderIntegrationRow)
            .where(ProviderIntegrationRow.project_id == project_id)
            .order_by(ProviderIntegrationRow.created_at, ProviderIntegrationRow.id)
        )
        return ListProviderIntegrationsResult(
            items=tuple(self._provider_integration_result(row) for row in rows)
        )

    async def get_provider_credential(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ProviderCredential | None:
        row = await self.session.scalar(
            select(ProviderIntegrationRow)
            .where(
                ProviderIntegrationRow.id == connector_id,
                ProviderIntegrationRow.project_id == project_id,
            )
            .with_for_update(read=True)
        )
        if row is None:
            return None
        return self._integration_credential(row)

    async def get_provider_integration(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ProviderIntegration | None:
        row = await self.session.scalar(
            select(ProviderIntegrationRow)
            .where(
                ProviderIntegrationRow.id == connector_id,
                ProviderIntegrationRow.project_id == project_id,
            )
            .with_for_update()
        )
        if row is None:
            return None
        return ProviderIntegration(
            id=row.id,
            project_id=row.project_id,
            provider=Provider(row.provider),
            external_account_id=row.external_account_id,
            connected_by=row.connected_by,
            connected=row.connected,
        )

    async def list_repositories_for_connector(
        self, *, project_id: UUID, connector_id: UUID
    ) -> tuple[Repository, ...]:
        rows = await self.session.scalars(
            select(RepositoryRow)
            .where(
                RepositoryRow.project_id == project_id,
                RepositoryRow.connector_id == connector_id,
            )
            .order_by(RepositoryRow.id)
            .with_for_update()
        )
        return tuple(self._repository_from_row(row) for row in rows)

    async def get_provider_integration_by_account(
        self, *, project_id: UUID, provider: str, external_account_id: str
    ) -> ProviderIntegration | None:
        row = await self.session.scalar(
            select(ProviderIntegrationRow)
            .where(
                ProviderIntegrationRow.project_id == project_id,
                ProviderIntegrationRow.provider == provider,
                ProviderIntegrationRow.external_account_id == external_account_id,
            )
            .with_for_update()
        )
        if row is None:
            return None
        return ProviderIntegration(
            id=row.id,
            project_id=row.project_id,
            provider=Provider(row.provider),
            external_account_id=row.external_account_id,
            connected_by=row.connected_by,
            connected=row.connected,
        )

    def _integration_credential(self, row: ProviderIntegrationRow) -> ProviderCredential | None:
        if not row.credential_ciphertext or not row.credential_key_id:
            return None
        cipher = self._required_cipher()
        return cipher.decrypt(row.id, row.credential_ciphertext, row.credential_key_id)

    async def connect_repository(self, repository: Repository) -> bool:
        try:
            row = await self.session.scalar(
                select(RepositoryRow)
                .where(
                    RepositoryRow.project_id == repository.project_id,
                    RepositoryRow.provider == repository.provider.value,
                    RepositoryRow.provider_repository_id == repository.provider_repository_id,
                )
                .with_for_update()
            )
            if row is None:
                result = await self.session.execute(
                    insert(RepositoryRow)
                    .values(
                        id=repository.id,
                        project_id=repository.project_id,
                        connector_id=repository.integration_id,
                        provider=repository.provider.value,
                        provider_repository_id=repository.provider_repository_id,
                        slug=repository.slug.value,
                        web_url=repository.web_url,
                        default_branch=repository.default_branch,
                        connected=repository.connected,
                        connected_at=func.now(),
                    )
                    .on_conflict_do_nothing()
                )
                return bool(result.rowcount == 1)  # type: ignore[attr-defined]
            if (
                row.id != repository.id
                or row.connector_id != repository.integration_id
                or row.connected
            ):
                return False
            result = await self.session.execute(
                update(RepositoryRow)
                .where(
                    RepositoryRow.id == repository.id,
                    RepositoryRow.project_id == repository.project_id,
                    RepositoryRow.connector_id == repository.integration_id,
                    RepositoryRow.provider == repository.provider.value,
                    RepositoryRow.provider_repository_id == repository.provider_repository_id,
                    RepositoryRow.connected.is_(False),
                )
                .values(
                    slug=repository.slug.value,
                    web_url=repository.web_url,
                    default_branch=repository.default_branch,
                    connected=repository.connected,
                    connected_at=func.now(),
                )
            )
            return bool(result.rowcount == 1)  # type: ignore[attr-defined]
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def get_repository_state(
        self, *, project_id: UUID, repository_id: UUID
    ) -> Repository | None:
        row = await self.session.scalar(
            select(RepositoryRow)
            .where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
            )
            .with_for_update()
        )
        return None if row is None else self._repository_from_row(row)

    async def get_repository_by_provider_id(
        self, *, project_id: UUID, connector_id: UUID, provider_repository_id: str
    ) -> Repository | None:
        row = await self.session.scalar(
            select(RepositoryRow)
            .where(
                RepositoryRow.project_id == project_id,
                RepositoryRow.connector_id == connector_id,
                RepositoryRow.provider_repository_id == provider_repository_id,
            )
            .with_for_update()
        )
        return None if row is None else self._repository_from_row(row)

    async def connected_provider_repository_ids(
        self, *, project_id: UUID, connector_id: UUID
    ) -> frozenset[str]:
        rows = await self.session.scalars(
            select(RepositoryRow.provider_repository_id).where(
                RepositoryRow.project_id == project_id,
                RepositoryRow.connector_id == connector_id,
                RepositoryRow.connected.is_(True),
            )
        )
        return frozenset(rows)

    async def save_repository(self, repository: Repository) -> bool:
        result = await self.session.execute(
            update(RepositoryRow)
            .where(
                RepositoryRow.id == repository.id,
                RepositoryRow.project_id == repository.project_id,
            )
            .values(connected=repository.connected)
        )
        return bool(result.rowcount == 1)  # type: ignore[attr-defined]

    async def revoke_all_repository_access(self, *, project_id: UUID, repository_id: UUID) -> None:
        repository_ids = select(RepositoryRow.id).where(
            RepositoryRow.project_id == project_id,
            RepositoryRow.id == repository_id,
        )
        await self.session.execute(
            delete(RepositoryAccessRow).where(
                RepositoryAccessRow.repository_id == repository_ids.scalar_subquery()
            )
        )

    async def get_repository(
        self, *, project_id: UUID, repository_id: UUID
    ) -> GetRepositoryResult | None:
        row = await self.session.scalar(
            select(RepositoryRow).where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
            )
        )
        if row is None:
            return None
        return GetRepositoryResult(
            id=row.id,
            project_id=row.project_id,
            connector_id=row.connector_id,
            provider=row.provider,
            provider_repository_id=row.provider_repository_id,
            slug=row.slug,
            web_url=row.web_url,
            default_branch=row.default_branch,
            connected=row.connected,
        )

    async def list_repositories(
        self,
        *,
        project_id: UUID,
        user_id: UUID,
        visibility: Literal["all", "assigned"],
    ) -> ListRepositoriesResult:
        statement = select(RepositoryRow).where(RepositoryRow.project_id == project_id)
        if visibility == "assigned":
            statement = statement.where(
                select(RepositoryAccessRow.repository_id)
                .where(
                    RepositoryAccessRow.repository_id == RepositoryRow.id,
                    RepositoryAccessRow.user_id == user_id,
                )
                .exists()
            )
        rows = await self.session.scalars(statement.order_by(RepositoryRow.slug, RepositoryRow.id))
        return ListRepositoriesResult(
            items=tuple(
                RepositoryDetails(
                    id=row.id,
                    project_id=row.project_id,
                    connector_id=row.connector_id,
                    provider=row.provider,
                    provider_repository_id=row.provider_repository_id,
                    slug=row.slug,
                    web_url=row.web_url,
                    default_branch=row.default_branch,
                    connected=row.connected,
                )
                for row in rows
            )
        )

    async def grant_repository_access(self, access: RepositoryAccess) -> None:
        statement = insert(RepositoryAccessRow).values(
            project_id=access.project_id,
            repository_id=access.repository_id,
            user_id=access.user_id,
            role=access.role.value,
        )
        await self.session.execute(
            statement.on_conflict_do_update(
                index_elements=[
                    RepositoryAccessRow.repository_id,
                    RepositoryAccessRow.user_id,
                ],
                set_={
                    "project_id": statement.excluded.project_id,
                    "role": access.role.value,
                },
            )
        )

    async def revoke_repository_access(
        self, *, project_id: UUID, repository_id: UUID, user_id: UUID
    ) -> None:
        project = await self.session.scalar(
            select(ProjectRow).where(ProjectRow.id == project_id).with_for_update()
        )
        if project is None:
            return
        repository = await self.session.scalar(
            select(RepositoryRow)
            .where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
            )
            .with_for_update()
        )
        if repository is None:
            return
        await self.session.execute(
            delete(RepositoryAccessRow).where(
                RepositoryAccessRow.repository_id == repository_id,
                RepositoryAccessRow.user_id == user_id,
            )
        )

    async def find_repositories_by_provider_id(
        self, *, provider_repository_id: str
    ) -> tuple[Repository, ...]:
        try:
            rows = await self.session.scalars(
                select(RepositoryRow).where(
                    RepositoryRow.provider == Provider.GITHUB.value,
                    RepositoryRow.provider_repository_id == provider_repository_id,
                )
            )
            return tuple(self._repository_from_row(row) for row in rows)
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_repository_members(
        self, *, project_id: UUID, repository_id: UUID
    ) -> ListRepositoryMembersResult | None:
        exists = await self.session.scalar(
            select(RepositoryRow.id).where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
            )
        )
        if exists is None:
            return None
        rows = await self.session.scalars(
            select(RepositoryAccessRow)
            .where(RepositoryAccessRow.repository_id == repository_id)
            .order_by(RepositoryAccessRow.user_id)
        )
        return ListRepositoryMembersResult(
            items=tuple(RepositoryMemberResult(user_id=row.user_id, role=row.role) for row in rows)
        )

    @staticmethod
    def _provider_integration_result(row: ProviderIntegrationRow) -> ProviderIntegrationDetails:
        return ProviderIntegrationDetails(
            id=row.id,
            project_id=row.project_id,
            provider=row.provider,
            account=row.external_account_id,
            connected_by=row.connected_by,
            connected_at=row.created_at,
            connected=row.connected,
        )

    @staticmethod
    def _repository_from_row(row: RepositoryRow) -> Repository:
        return Repository(
            id=row.id,
            project_id=row.project_id,
            integration_id=row.connector_id,
            provider=Provider(row.provider),
            provider_repository_id=row.provider_repository_id,
            slug=RepositorySlug(row.slug),
            web_url=row.web_url,
            default_branch=row.default_branch,
            connected=row.connected,
        )

    def _required_cipher(self) -> ProviderCredentialCipher:
        if self.cipher is None:
            raise ProviderCredentialError("credential_encryption_unavailable")
        return self.cipher
