"""SQL persistence for project connectors, repositories and local repository roles."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.source_control import (
    GitHubConnectionAttempt,
    GitHubInstallation,
    SourceControlRepository,
)
from hub.application.shared.errors import ledger_unavailable
from hub.application.source_control.connections.queries import (
    ListSourceControlConnectionsReader,
    ListSourceControlConnectionsResult,
    SourceControlConnectionDetails,
)
from hub.application.source_control.repositories.queries import (
    GetRepositoryReader,
    GetRepositoryResult,
    ListRepositoriesReader,
    ListRepositoriesResult,
    ListRepositoryMembersReader,
    ListRepositoryMembersResult,
    RepositoryDetails,
    RepositoryMemberResult,
)
from hub.domain.source_control.connected_repository import ConnectedRepository, RepositorySlug
from hub.domain.source_control.connection import SourceControlConnection, SourceControlProvider
from hub.domain.source_control.repository_access import RepositoryAccess
from hub.infra.persistence.models.project import ProjectRow
from hub.infra.persistence.models.source_control import (
    GitHubConnectionAttemptRow,
    RepositoryAccessRow,
    RepositoryRow,
    SourceControlConnectionRow,
)


class SQLAlchemySourceControlRepository(
    SourceControlRepository,
    GetRepositoryReader,
    ListSourceControlConnectionsReader,
    ListRepositoriesReader,
    ListRepositoryMembersReader,
):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_connection_attempt(self, attempt: GitHubConnectionAttempt) -> None:
        self.session.add(
            GitHubConnectionAttemptRow(
                **{
                    "state_digest": attempt.state_digest,
                    "project_id": attempt.project_id,
                    "user_id": attempt.user_id,
                    "session_id": attempt.session_id,
                    "pkce_challenge": attempt.pkce_challenge,
                    "status": attempt.status,
                    "expires_at": attempt.expires_at,
                }
            )
        )

    async def get_connection_attempt(self, state_digest: str) -> GitHubConnectionAttempt | None:
        row = await self.session.scalar(
            select(GitHubConnectionAttemptRow)
            .where(GitHubConnectionAttemptRow.state_digest == state_digest)
            .with_for_update()
        )
        if row is None:
            return None
        return GitHubConnectionAttempt(
            state_digest=row.state_digest,
            project_id=row.project_id,
            user_id=row.user_id,
            session_id=row.session_id,
            pkce_challenge=row.pkce_challenge,
            status=row.status,  # type: ignore[arg-type]
            expires_at=row.expires_at,
            installation_id=row.installation_id,
            account_id=row.account_id,
            account_login=row.account_login,
        )

    async def update_connection_attempt(self, attempt: GitHubConnectionAttempt) -> None:
        await self.session.execute(
            update(GitHubConnectionAttemptRow)
            .where(GitHubConnectionAttemptRow.state_digest == attempt.state_digest)
            .values(
                status=attempt.status,
                installation_id=attempt.installation_id,
                account_id=attempt.account_id,
                account_login=attempt.account_login,
            )
        )

    async def complete_connection_attempt(self, state_digest: str) -> None:
        await self.session.execute(
            delete(GitHubConnectionAttemptRow).where(
                GitHubConnectionAttemptRow.state_digest == state_digest
            )
        )

    async def connect_source_control(
        self, *, integration: SourceControlConnection, now: datetime
    ) -> bool:
        try:
            row = await self.session.scalar(
                select(SourceControlConnectionRow)
                .where(
                    SourceControlConnectionRow.id == integration.id,
                    SourceControlConnectionRow.project_id == integration.project_id,
                )
                .with_for_update()
            )
            if row is None:
                result = await self.session.execute(
                    insert(SourceControlConnectionRow)
                    .values(
                        id=integration.id,
                        project_id=integration.project_id,
                        provider=integration.provider.value,
                        account_login=integration.account_login,
                        installation_id=integration.installation_id,
                        account_id=integration.account_id,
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
                or (row.account_id is not None and row.account_id != integration.account_id)
            ):
                return False
            result = await self.session.execute(
                update(SourceControlConnectionRow)
                .where(
                    SourceControlConnectionRow.id == integration.id,
                    SourceControlConnectionRow.project_id == integration.project_id,
                    SourceControlConnectionRow.connected.is_(False),
                    SourceControlConnectionRow.provider == integration.provider.value,
                    or_(
                        SourceControlConnectionRow.account_id.is_(None),
                        SourceControlConnectionRow.account_id == integration.account_id,
                    ),
                )
                .values(
                    account_login=integration.account_login,
                    installation_id=integration.installation_id,
                    account_id=integration.account_id,
                    connected_by=integration.connected_by,
                    connected=integration.connected,
                    created_at=now,
                )
            )
            return bool(result.rowcount == 1)  # type: ignore[attr-defined]
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def disconnect_source_control(self, integration: SourceControlConnection) -> bool:
        try:
            result = await self.session.execute(
                update(SourceControlConnectionRow)
                .where(
                    SourceControlConnectionRow.id == integration.id,
                    SourceControlConnectionRow.project_id == integration.project_id,
                    SourceControlConnectionRow.connected.is_(True),
                )
                .values(
                    connected=integration.connected,
                    installation_id=None,
                )
            )
            return bool(result.rowcount == 1)  # type: ignore[attr-defined]
        except SQLAlchemyError as error:
            raise ledger_unavailable() from error

    async def list_source_control_connections(
        self, *, project_id: UUID
    ) -> ListSourceControlConnectionsResult:
        rows = await self.session.scalars(
            select(SourceControlConnectionRow)
            .where(SourceControlConnectionRow.project_id == project_id)
            .order_by(SourceControlConnectionRow.created_at, SourceControlConnectionRow.id)
        )
        return ListSourceControlConnectionsResult(
            items=tuple(self._provider_integration_result(row) for row in rows)
        )

    async def get_installation(
        self, *, project_id: UUID, connector_id: UUID
    ) -> GitHubInstallation | None:
        row = await self.session.scalar(
            select(SourceControlConnectionRow)
            .where(
                SourceControlConnectionRow.id == connector_id,
                SourceControlConnectionRow.project_id == project_id,
            )
            .with_for_update(read=True)
        )
        if row is None:
            return None
        if not row.connected or row.installation_id is None:
            return None
        return GitHubInstallation(row.installation_id)

    async def get_source_control_connection(
        self, *, project_id: UUID, connector_id: UUID
    ) -> SourceControlConnection | None:
        row = await self.session.scalar(
            select(SourceControlConnectionRow)
            .where(
                SourceControlConnectionRow.id == connector_id,
                SourceControlConnectionRow.project_id == project_id,
            )
            .with_for_update()
        )
        if row is None:
            return None
        return SourceControlConnection(
            id=row.id,
            project_id=row.project_id,
            provider=SourceControlProvider(row.provider),
            account_login=row.account_login,
            connected_by=row.connected_by,
            connected=row.connected,
            installation_id=row.installation_id,
            account_id=row.account_id,
        )

    async def list_repositories_for_connector(
        self, *, project_id: UUID, connector_id: UUID
    ) -> tuple[ConnectedRepository, ...]:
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

    async def get_connection_by_account(
        self, *, project_id: UUID, provider: str, account_id: int, account_login: str
    ) -> SourceControlConnection | None:
        row = await self.session.scalar(
            select(SourceControlConnectionRow)
            .where(
                SourceControlConnectionRow.project_id == project_id,
                SourceControlConnectionRow.provider == provider,
                or_(
                    SourceControlConnectionRow.account_id == account_id,
                    and_(
                        SourceControlConnectionRow.account_id.is_(None),
                        SourceControlConnectionRow.account_login == account_login,
                    ),
                ),
            )
            .with_for_update()
        )
        if row is None:
            return None
        return SourceControlConnection(
            id=row.id,
            project_id=row.project_id,
            provider=SourceControlProvider(row.provider),
            account_login=row.account_login,
            connected_by=row.connected_by,
            connected=row.connected,
            installation_id=row.installation_id,
            account_id=row.account_id,
        )

    async def connect_repository(self, repository: ConnectedRepository) -> bool:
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
                        connector_id=repository.connection_id,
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
                or row.connector_id != repository.connection_id
                or row.connected
            ):
                return False
            result = await self.session.execute(
                update(RepositoryRow)
                .where(
                    RepositoryRow.id == repository.id,
                    RepositoryRow.project_id == repository.project_id,
                    RepositoryRow.connector_id == repository.connection_id,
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
    ) -> ConnectedRepository | None:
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
    ) -> ConnectedRepository | None:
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

    async def save_repository(self, repository: ConnectedRepository) -> bool:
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
    ) -> tuple[ConnectedRepository, ...]:
        try:
            rows = await self.session.scalars(
                select(RepositoryRow).where(
                    RepositoryRow.provider == SourceControlProvider.GITHUB.value,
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
    def _provider_integration_result(
        row: SourceControlConnectionRow,
    ) -> SourceControlConnectionDetails:
        return SourceControlConnectionDetails(
            id=row.id,
            project_id=row.project_id,
            provider=row.provider,
            account=row.account_login,
            connected_by=row.connected_by,
            connected_at=row.created_at,
            connected=row.connected,
        )

    @staticmethod
    def _repository_from_row(row: RepositoryRow) -> ConnectedRepository:
        return ConnectedRepository(
            id=row.id,
            project_id=row.project_id,
            connection_id=row.connector_id,
            provider=SourceControlProvider(row.provider),
            provider_repository_id=row.provider_repository_id,
            slug=RepositorySlug(row.slug),
            web_url=row.web_url,
            default_branch=row.default_branch,
            connected=row.connected,
        )
