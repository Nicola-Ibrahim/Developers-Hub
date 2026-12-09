"""SQLAlchemy implementation of identity's API token repository."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from identity.application.shared.errors import IdentityUnavailable
from identity.domain.aggregates.api_token import ApiTokenAuthenticationDetails
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.domain.records import ApiTokenStatus, PersonalApiToken
from identity.infra.persistence.models.api_token import ApiAccessTokenRow
from identity.infra.persistence.models.user import InternalUserRow


class SQLAlchemyApiTokenRepository(ApiTokenRepository):
    """Identity persistence bound to an operation-scoped session."""

    def __init__(self, session: AsyncSession, project_access: IdentityProjectAccess) -> None:
        self._session = session
        self._project_access = project_access
        self._rotation_rows: dict[UUID, ApiAccessTokenRow] = {}

    async def find_token_credential(self, digest: str) -> ApiTokenAuthenticationDetails | None:
        try:
            # Token rotation also locks the token before the user and membership rows.
            token = await self._session.scalar(
                select(ApiAccessTokenRow)
                .where(ApiAccessTokenRow.digest == digest)
                .with_for_update(read=True, of=ApiAccessTokenRow)
                .execution_options(populate_existing=True)
            )
            if token is None:
                return None
            user_active: bool | None = await self._session.scalar(
                select(InternalUserRow.active)
                .where(InternalUserRow.id == token.user_id)
                .with_for_update(read=True, of=InternalUserRow)
            )
            if user_active is None:
                return None
            role = await self._project_access.lock_project_membership_role(
                token.user_id, token.project_id, shared=True
            )
            if role is None:
                return None
            return ApiTokenAuthenticationDetails(
                token_id=token.id,
                user_id=token.user_id,
                project_id=token.project_id,
                role=role,
                scopes=tuple(token.scopes),
                user_active=user_active,
                expires_at=token.expires_at,
                revoked_at=token.revoked_at,
            )
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def list_personal_tokens(
        self,
        user_id: UUID,
        project_id: UUID | None,
        *,
        limit: int = 50,
        before: tuple[datetime, UUID] | None = None,
        revoked: bool | None = None,
    ) -> tuple[PersonalApiToken, ...]:
        query = select(ApiAccessTokenRow).where(ApiAccessTokenRow.user_id == user_id)
        if project_id is not None:
            query = query.where(ApiAccessTokenRow.project_id == project_id)
        if before is not None:
            query = query.where(tuple_(ApiAccessTokenRow.created_at, ApiAccessTokenRow.id) < before)
        if revoked is not None:
            query = query.where(
                ApiAccessTokenRow.revoked_at.is_not(None)
                if revoked
                else ApiAccessTokenRow.revoked_at.is_(None)
            )
        rows = (
            await self._session.scalars(
                query.order_by(
                    ApiAccessTokenRow.created_at.desc(), ApiAccessTokenRow.id.desc()
                ).limit(limit)
            )
        ).all()
        return tuple(
            PersonalApiToken(
                row.id,
                row.name,
                row.project_id,
                tuple(row.scopes),
                row.expires_at,
                row.revoked_at,
                created_at=row.created_at,
            )
            for row in rows
        )

    async def create_personal_token(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        name: str,
        digest: str,
        scopes: tuple[str, ...],
        created_at: datetime,
        expires_at: datetime,
    ) -> UUID:
        try:
            row = ApiAccessTokenRow(
                user_id=user_id,
                project_id=project_id,
                name=name,
                digest=digest,
                scopes=list(scopes),
                created_at=created_at,
                expires_at=expires_at,
                revoked_at=None,
            )
            self._session.add(row)
            await self._session.flush()
            return row.id
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def rotate_personal_token(
        self,
        *,
        previous: PersonalApiToken,
        replacement: PersonalApiToken,
        digest: str,
    ) -> None:
        try:
            row = self._rotation_rows.pop(previous.token_id, None)
            if (
                row is None
                or row.project_id != previous.project_id
                or row.name != previous.name
                or tuple(row.scopes) != previous.scopes
                or row.expires_at != previous.expires_at
                or row.revoked_at != previous.revoked_at
                or row.project_id != replacement.project_id
                or replacement.token_id == previous.token_id
            ):
                raise RuntimeError("Token must be loaded for rotation by this repository")
            row.revoked_at = previous.revoked_at
            replacement_row = ApiAccessTokenRow(
                id=replacement.token_id,
                user_id=row.user_id,
                project_id=replacement.project_id,
                name=replacement.name,
                digest=digest,
                scopes=list(replacement.scopes),
                created_at=replacement.created_at,
                expires_at=replacement.expires_at,
                revoked_at=None,
            )
            self._session.add(replacement_row)
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def load_personal_token_for_rotation(
        self, *, user_id: UUID, token_id: UUID
    ) -> PersonalApiToken | None:
        try:
            row = await self._session.scalar(
                select(ApiAccessTokenRow)
                .where(ApiAccessTokenRow.id == token_id, ApiAccessTokenRow.user_id == user_id)
                .with_for_update()
            )
            if row is None:
                return None
            self._rotation_rows[row.id] = row
            return PersonalApiToken(
                row.id,
                row.name,
                row.project_id,
                tuple(row.scopes),
                row.expires_at,
                row.revoked_at,
                created_at=row.created_at,
            )
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def lock_personal_token(
        self, token_id: UUID, *, user_id: UUID | None = None
    ) -> ApiTokenStatus | None:
        try:
            query = select(ApiAccessTokenRow).where(ApiAccessTokenRow.id == token_id)
            if user_id is not None:
                query = query.where(ApiAccessTokenRow.user_id == user_id)
            row = await self._session.scalar(query.with_for_update(of=ApiAccessTokenRow))
            if row is None:
                return None
            return ApiTokenStatus(row.id, row.user_id, row.project_id, row.revoked_at)
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def revoke_personal_token(self, *, user_id: UUID, token_id: UUID, now: datetime) -> bool:
        try:
            row = await self._session.scalar(
                select(ApiAccessTokenRow)
                .where(ApiAccessTokenRow.id == token_id, ApiAccessTokenRow.user_id == user_id)
                .with_for_update()
            )
            if row is None:
                return False
            if row.revoked_at is None:
                row.revoked_at = now
            return True
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def find_api_token(self, token_id: UUID) -> ApiTokenStatus | None:
        """Load a token row under lock for transactional revocation."""
        try:
            token = await self._session.get(
                ApiAccessTokenRow, token_id, with_for_update=True, populate_existing=True
            )
            if token is None:
                return None
            return ApiTokenStatus(token.id, token.user_id, token.project_id, token.revoked_at)
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc

    async def revoke_api_token(self, token_id: UUID, revoked_at: datetime) -> None:
        try:
            token = await self._session.get(ApiAccessTokenRow, token_id)
            if token is not None:
                token.revoked_at = revoked_at
        except SQLAlchemyError as exc:
            raise IdentityUnavailable() from exc
