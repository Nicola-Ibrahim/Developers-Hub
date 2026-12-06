"""SQL persistence for project connectors, repositories and local repository roles."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.integrations import (
    ConnectorCredential,
    ConnectorDetails,
    IntegrationRepository,
    RepositoryDetails,
    RepositoryMember,
)
from hub.application.interfaces.provider_credentials import ProviderCredentialCipher
from hub.application.shared.errors import PlatformRequestError, ledger_unavailable
from hub.domain.integrations.connected_repository import ConnectedRepository
from hub.domain.integrations.connector import Connector
from hub.domain.integrations.provider import Provider
from hub.domain.integrations.repository_access import RepositoryAccess
from hub.infra.persistence.models.integrations import (
    ConnectedRepositoryRow,
    ConnectorRow,
    RepositoryAccessRow,
)
from hub.infra.persistence.models.project_access import ProjectMembershipRow


class SQLAlchemyIntegrationRepository(IntegrationRepository):
    def __init__(self, session: AsyncSession, cipher: ProviderCredentialCipher | None) -> None:
        self.session = session
        self.cipher = cipher

    async def connect_provider(
        self, *, connector: Connector, access_token: str, now: datetime
    ) -> ConnectorDetails:
        cipher = self._required_cipher()
        try:
            row = ConnectorRow(
                id=connector.id,
                project_id=connector.project_id,
                provider=connector.provider.value,
                external_account_id=connector.external_account_id,
                access_token_ciphertext=cipher.encrypt(connector.id, access_token),
                credential_key_id=cipher.key_id,
                connected_by=connector.connected_by,
                created_at=now,
            )
            self.session.add(row)
            await self.session.flush()
            return self._connector_details(row)
        except IntegrityError as error:
            raise PlatformRequestError(
                "connector_conflict", "This GitHub account is already connected", 409
            ) from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def disconnect_provider(self, *, project_id: UUID, connector_id: UUID) -> None:
        try:
            result = await self.session.execute(
                delete(ConnectorRow).where(
                    ConnectorRow.id == connector_id,
                    ConnectorRow.project_id == project_id,
                )
            )
            if result.rowcount == 0:  # type: ignore[attr-defined]
                raise PlatformRequestError(
                    "connector_not_found", "GitHub connector was not found", 404
                )
        except PlatformRequestError:
            raise
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_connectors(self, *, project_id: UUID) -> tuple[ConnectorDetails, ...]:
        rows = await self.session.scalars(
            select(ConnectorRow)
            .where(ConnectorRow.project_id == project_id)
            .order_by(ConnectorRow.created_at, ConnectorRow.id)
        )
        return tuple(self._connector_details(row) for row in rows)

    async def get_connector_credential(
        self, *, project_id: UUID, connector_id: UUID
    ) -> ConnectorCredential:
        row = await self.session.scalar(
            select(ConnectorRow).where(
                ConnectorRow.id == connector_id,
                ConnectorRow.project_id == project_id,
            )
        )
        if row is None:
            raise PlatformRequestError("connector_not_found", "GitHub connector was not found", 404)
        cipher = self._required_cipher()
        connector = Connector(
            id=row.id,
            project_id=row.project_id,
            provider=Provider(row.provider),
            external_account_id=row.external_account_id,
            connected_by=row.connected_by,
        )
        return ConnectorCredential(
            connector,
            cipher.decrypt(row.id, row.access_token_ciphertext, row.credential_key_id),
        )

    async def connect_repository(self, repository: ConnectedRepository) -> RepositoryDetails:
        connector = await self.session.scalar(
            select(ConnectorRow).where(
                ConnectorRow.id == repository.connector_id,
                ConnectorRow.project_id == repository.project_id,
                ConnectorRow.provider == repository.provider.value,
            )
        )
        if connector is None:
            raise PlatformRequestError("connector_not_found", "GitHub connector was not found", 404)
        try:
            row = ConnectedRepositoryRow(
                id=repository.id,
                project_id=repository.project_id,
                connector_id=repository.connector_id,
                provider=repository.provider.value,
                provider_repository_id=repository.provider_repository_id,
                slug=repository.slug.value,
                web_url=repository.web_url,
                default_branch=repository.default_branch,
            )
            self.session.add(row)
            await self.session.flush()
            return self._repository_details(row)
        except IntegrityError as error:
            raise PlatformRequestError(
                "repository_already_connected",
                "Repository is already connected to this project",
                409,
            ) from error
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def disconnect_repository(self, *, project_id: UUID, repository_id: UUID) -> None:
        result = await self.session.execute(
            delete(ConnectedRepositoryRow).where(
                ConnectedRepositoryRow.id == repository_id,
                ConnectedRepositoryRow.project_id == project_id,
            )
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )

    async def get_repository(
        self, *, project_id: UUID, repository_id: UUID, user_id: UUID
    ) -> RepositoryDetails | None:
        row = await self.session.scalar(
            select(ConnectedRepositoryRow)
            .join(
                ProjectMembershipRow,
                ProjectMembershipRow.project_id == ConnectedRepositoryRow.project_id,
            )
            .outerjoin(
                RepositoryAccessRow,
                RepositoryAccessRow.repository_id == ConnectedRepositoryRow.id,
            )
            .where(
                ConnectedRepositoryRow.id == repository_id,
                ConnectedRepositoryRow.project_id == project_id,
                ProjectMembershipRow.user_id == user_id,
                (ProjectMembershipRow.role == "admin") | (RepositoryAccessRow.user_id == user_id),
            )
            .distinct()
        )
        return self._repository_details(row) if row is not None else None

    async def list_repositories(
        self, *, project_id: UUID, user_id: UUID
    ) -> tuple[RepositoryDetails, ...]:
        rows = await self.session.scalars(
            select(ConnectedRepositoryRow)
            .join(
                ProjectMembershipRow,
                ProjectMembershipRow.project_id == ConnectedRepositoryRow.project_id,
            )
            .outerjoin(
                RepositoryAccessRow,
                RepositoryAccessRow.repository_id == ConnectedRepositoryRow.id,
            )
            .where(ConnectedRepositoryRow.project_id == project_id)
            .where(
                ProjectMembershipRow.user_id == user_id,
                (ProjectMembershipRow.role == "admin") | (RepositoryAccessRow.user_id == user_id),
            )
            .distinct()
            .order_by(ConnectedRepositoryRow.slug, ConnectedRepositoryRow.id)
        )
        return tuple(self._repository_details(row) for row in rows)

    async def grant_repository_access(self, *, project_id: UUID, access: RepositoryAccess) -> None:
        repository = await self.session.scalar(
            select(ConnectedRepositoryRow).where(
                ConnectedRepositoryRow.id == access.repository_id,
                ConnectedRepositoryRow.project_id == project_id,
            )
        )
        if repository is None:
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )
        membership = await self.session.get(
            ProjectMembershipRow, (access.user_id, repository.project_id)
        )
        if membership is None:
            raise PlatformRequestError(
                "project_member_required",
                "Repository access can only be granted to a project member",
                409,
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

    async def revoke_repository_access(
        self, *, project_id: UUID, repository_id: UUID, user_id: UUID
    ) -> None:
        await self.session.execute(
            delete(RepositoryAccessRow)
            .where(
                RepositoryAccessRow.repository_id == repository_id,
                RepositoryAccessRow.user_id == user_id,
            )
            .where(
                RepositoryAccessRow.repository_id.in_(
                    select(ConnectedRepositoryRow.id).where(
                        ConnectedRepositoryRow.project_id == project_id
                    )
                )
            )
        )

    async def list_repository_members(
        self, *, project_id: UUID, repository_id: UUID
    ) -> tuple[RepositoryMember, ...]:
        exists = await self.session.scalar(
            select(ConnectedRepositoryRow.id).where(
                ConnectedRepositoryRow.id == repository_id,
                ConnectedRepositoryRow.project_id == project_id,
            )
        )
        if exists is None:
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )
        rows = await self.session.scalars(
            select(RepositoryAccessRow)
            .where(RepositoryAccessRow.repository_id == repository_id)
            .order_by(RepositoryAccessRow.user_id)
        )
        return tuple(RepositoryMember(row.user_id, row.role) for row in rows)

    async def repository_for_user(
        self, *, project_id: UUID, repository_id: UUID, user_id: UUID, write: bool
    ) -> tuple[RepositoryDetails, ConnectorCredential]:
        row = await self.session.scalar(
            select(ConnectedRepositoryRow)
            .join(ConnectorRow, ConnectorRow.id == ConnectedRepositoryRow.connector_id)
            .where(
                ConnectedRepositoryRow.id == repository_id,
                ConnectedRepositoryRow.project_id == project_id,
                ConnectorRow.project_id == project_id,
            )
        )
        if row is None:
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )
        membership = await self.session.get(ProjectMembershipRow, (user_id, project_id))
        if membership is None:
            raise PlatformRequestError(
                "repository_not_found", "Connected repository was not found", 404
            )
        repository_role = await self.session.get(RepositoryAccessRow, (repository_id, user_id))
        allowed = membership.role == "admin" or (
            repository_role is not None
            and repository_role.role in ({"editor"} if write else {"editor", "viewer"})
        )
        if not allowed:
            raise PlatformRequestError(
                "repository_access_denied", "Repository access is not permitted", 403
            )
        credential = await self.get_connector_credential(
            project_id=project_id, connector_id=row.connector_id
        )
        return self._repository_details(row), credential

    @staticmethod
    def _connector_details(row: ConnectorRow) -> ConnectorDetails:
        return ConnectorDetails(
            row.id,
            row.project_id,
            row.provider,
            row.external_account_id,
            row.connected_by,
            row.created_at,
        )

    @staticmethod
    def _repository_details(row: ConnectedRepositoryRow) -> RepositoryDetails:
        return RepositoryDetails(
            row.id,
            row.project_id,
            row.connector_id,
            row.provider,
            row.provider_repository_id,
            row.slug,
            row.web_url,
            row.default_branch,
        )

    def _required_cipher(self) -> ProviderCredentialCipher:
        if self.cipher is None:
            raise PlatformRequestError(
                "credential_encryption_unavailable",
                "Provider credential encryption is not configured",
                503,
            )
        return self.cipher
