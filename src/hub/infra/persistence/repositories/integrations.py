"""SQL persistence for project connectors, repositories and local repository roles."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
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
    RepositoryProviderAccess,
)
from hub.application.shared.errors import HubApplicationError, ledger_unavailable
from hub.domain.integrations.access import RepositoryAccess
from hub.domain.integrations.integration import ProviderIntegration
from hub.domain.integrations.repository import Repository
from hub.infra.persistence.models.integrations import (
    ProviderIntegrationRow,
    RepositoryAccessRow,
    RepositoryRow,
)
from hub.infra.persistence.models.project_access import ProjectMembershipRow, ProjectRow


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
        self, *, integration: ProviderIntegration, access_token: str, now: datetime
    ) -> None:
        cipher = self._required_cipher()
        try:
            row = ProviderIntegrationRow(
                id=integration.id,
                project_id=integration.project_id,
                provider=integration.provider.value,
                external_account_id=integration.external_account_id,
                access_token_ciphertext=cipher.encrypt(integration.id, access_token),
                credential_key_id=cipher.key_id,
                connected_by=integration.connected_by,
                created_at=now,
            )
            self.session.add(row)
            await self.session.flush()
        except IntegrityError as error:
            raise HubApplicationError(
                "connector_conflict", "This GitHub account is already connected", kind="conflict"
            ) from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def disconnect_provider(self, *, project_id: UUID, connector_id: UUID) -> None:
        try:
            result = await self.session.execute(
                delete(ProviderIntegrationRow).where(
                    ProviderIntegrationRow.id == connector_id,
                    ProviderIntegrationRow.project_id == project_id,
                )
            )
            if result.rowcount == 0:  # type: ignore[attr-defined]
                raise HubApplicationError(
                    "connector_not_found", "GitHub connector was not found", kind="not_found"
                )
        except HubApplicationError:
            raise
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
    ) -> ProviderCredential:
        row = await self.session.scalar(
            select(ProviderIntegrationRow)
            .where(
                ProviderIntegrationRow.id == connector_id,
                ProviderIntegrationRow.project_id == project_id,
            )
            .with_for_update(read=True)
        )
        if row is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        return self._integration_credential(row)

    def _integration_credential(self, row: ProviderIntegrationRow) -> ProviderCredential:
        cipher = self._required_cipher()
        return ProviderCredential(
            cipher.decrypt(row.id, row.access_token_ciphertext, row.credential_key_id)
        )

    async def connect_repository(self, repository: Repository) -> None:
        connector = await self.session.scalar(
            select(ProviderIntegrationRow).where(
                ProviderIntegrationRow.id == repository.integration_id,
                ProviderIntegrationRow.project_id == repository.project_id,
                ProviderIntegrationRow.provider == repository.provider.value,
            )
        )
        if connector is None:
            raise HubApplicationError(
                "connector_not_found", "GitHub connector was not found", kind="not_found"
            )
        try:
            row = RepositoryRow(
                id=repository.id,
                project_id=repository.project_id,
                connector_id=repository.integration_id,
                provider=repository.provider.value,
                provider_repository_id=repository.provider_repository_id,
                slug=repository.slug.value,
                web_url=repository.web_url,
                default_branch=repository.default_branch,
            )
            self.session.add(row)
            await self.session.flush()
        except IntegrityError as error:
            raise HubApplicationError(
                "repository_already_connected",
                "Repository is already connected to this project",
                kind="conflict",
            ) from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def disconnect_repository(self, *, project_id: UUID, repository_id: UUID) -> None:
        result = await self.session.execute(
            delete(RepositoryRow).where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
            )
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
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
                )
                for row in rows
            )
        )

    async def grant_repository_access(self, *, project_id: UUID, access: RepositoryAccess) -> None:
        project = await self.session.scalar(
            select(ProjectRow).where(ProjectRow.id == project_id).with_for_update()
        )
        if project is None:
            raise HubApplicationError(
                "project_not_found", "Project was not found", kind="not_found"
            )
        repository = await self.session.scalar(
            select(RepositoryRow)
            .where(
                RepositoryRow.id == access.repository_id,
                RepositoryRow.project_id == project_id,
            )
            .with_for_update()
        )
        if repository is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        row = await self.session.get(RepositoryAccessRow, (access.repository_id, access.user_id))
        if row is None:
            self.session.add(
                RepositoryAccessRow(
                    repository_id=access.repository_id,
                    user_id=access.user_id,
                    role=access.role.value,
                )
            )
        else:
            row.role = access.role.value
        await self.session.flush()

    async def project_member_exists(self, *, project_id: UUID, user_id: UUID) -> bool:
        project = await self.session.scalar(
            select(ProjectRow).where(ProjectRow.id == project_id).with_for_update()
        )
        if project is None:
            return False
        membership = await self.session.scalar(
            select(ProjectMembershipRow)
            .where(
                ProjectMembershipRow.project_id == project_id,
                ProjectMembershipRow.user_id == user_id,
            )
            .with_for_update(read=True)
        )
        return membership is not None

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

    async def list_repository_members(
        self, *, project_id: UUID, repository_id: UUID
    ) -> ListRepositoryMembersResult:
        exists = await self.session.scalar(
            select(RepositoryRow.id).where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
            )
        )
        if exists is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        rows = await self.session.scalars(
            select(RepositoryAccessRow)
            .where(RepositoryAccessRow.repository_id == repository_id)
            .order_by(RepositoryAccessRow.user_id)
        )
        return ListRepositoryMembersResult(
            items=tuple(RepositoryMemberResult(user_id=row.user_id, role=row.role) for row in rows)
        )

    async def get_repository_provider_access(
        self, *, project_id: UUID, repository_id: UUID
    ) -> RepositoryProviderAccess:
        result = await self.session.execute(
            select(RepositoryRow, ProviderIntegrationRow)
            .join(ProviderIntegrationRow, ProviderIntegrationRow.id == RepositoryRow.connector_id)
            .where(
                RepositoryRow.id == repository_id,
                RepositoryRow.project_id == project_id,
                ProviderIntegrationRow.project_id == project_id,
            )
            .with_for_update(read=True)
        )
        found = result.first()
        if found is None:
            raise HubApplicationError(
                "repository_not_found", "Connected repository was not found", kind="not_found"
            )
        repository, connector = found
        credential = self._integration_credential(connector)
        return RepositoryProviderAccess(repository.slug, credential.access_token)

    @staticmethod
    def _provider_integration_result(row: ProviderIntegrationRow) -> ProviderIntegrationDetails:
        return ProviderIntegrationDetails(
            id=row.id,
            project_id=row.project_id,
            provider=row.provider,
            account=row.external_account_id,
            connected_by=row.connected_by,
            connected_at=row.created_at,
        )

    def _required_cipher(self) -> ProviderCredentialCipher:
        if self.cipher is None:
            raise HubApplicationError(
                "credential_encryption_unavailable",
                "Provider credential encryption is not configured",
                kind="unavailable",
            )
        return self.cipher
