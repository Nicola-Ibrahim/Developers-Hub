"""PostgreSQL transaction, ownership, membership, and rotation coverage."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_foundation_postgres import async_engine_for, dispatch_browser

from backend import BackendContainer
from backend_settings import BackendSettings
from hub.infra.persistence.models.project_access import (
    ProjectMembershipRow,
    ProjectRow,
)
from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.list_personal_tokens.query import ListPersonalTokensQuery
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.interfaces.dispatch import IdentityModule
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.infra.persistence.models.api_token import ApiAccessTokenRow
from identity.infra.persistence.models.session import SessionRow
from identity.infra.persistence.models.user import InternalUserRow
from identity.infra.security.opaque_secrets import PepperedTokenHasher
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.db.settings import DatabaseSettings

pytestmark = pytest.mark.postgres
ORIGIN = "http://localhost:3000"
PEPPER = "browser-test-pepper-" * 3


def test_personal_tokens_use_one_action_session_and_preserve_scope_project_and_expiry(
    postgres_engine,
):
    user_id, other_user = uuid4(), uuid4()
    project_a, project_b = uuid4(), uuid4()
    username, other_name = f"operator-{user_id}", f"operator-{other_user}"
    seeded_at = datetime.now(UTC)
    first_session, first_csrf = "first-session", "first-csrf"
    second_session, second_csrf = "second-session", "second-csrf"
    outsider_session, outsider_csrf = "outsider-session", "outsider-csrf"
    hasher = PepperedTokenHasher(PEPPER)
    with Session(postgres_engine) as session, session.begin():
        session.add_all(
            [
                InternalUserRow(id=user_id, name=username, active=True, credential_version=1),
                InternalUserRow(id=other_user, name=other_name, active=True, credential_version=1),
                ProjectRow(id=project_a, name=f"project-{project_a}"),
                ProjectRow(id=project_b, name=f"project-{project_b}"),
            ]
        )
        session.flush()
        session.add_all(
            [
                ProjectMembershipRow(user_id=user_id, project_id=project_a, role="developer"),
                ProjectMembershipRow(user_id=user_id, project_id=project_b, role="developer"),
                ProjectMembershipRow(user_id=other_user, project_id=project_a, role="developer"),
            ]
        )
        for owner_id, project_id, raw_token, raw_csrf in (
            (user_id, project_a, first_session, first_csrf),
            (user_id, project_b, second_session, second_csrf),
            (other_user, project_a, outsider_session, outsider_csrf),
        ):
            session.add(
                SessionRow(
                    id=uuid4(),
                    user_id=owner_id,
                    token_digest=hasher.digest(raw_token),
                    csrf_digest=hasher.digest(raw_csrf),
                    selected_project_id=project_id,
                    credential_version=1,
                    created_at=seeded_at,
                    last_seen_at=seeded_at,
                    idle_expires_at=seeded_at + timedelta(hours=8),
                    absolute_expires_at=seeded_at + timedelta(days=7),
                    revoked_at=None,
                )
            )

    database = async_engine_for(postgres_engine)
    backend_settings = BackendSettings(token_pepper=PEPPER)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost/devops_hub_test"
    )

    def first_credentials():
        return SessionCredentials(first_session, csrf_token=first_csrf)

    def second_credentials():
        return SessionCredentials(second_session, csrf_token=second_csrf)

    async def use_module(identity: IdentityModule, credentials: RequestCredentials):
        created_a, _ = await dispatch_browser(
            identity.execute,
            credentials,
            first_credentials(),
            CreatePersonalTokenCommand(
                actor_id=user_id, project_id=project_a, name="a", scopes=("catalog:read",), hours=1
            ),
        )
        created_b, _ = await dispatch_browser(
            identity.execute,
            credentials,
            second_credentials(),
            CreatePersonalTokenCommand(
                actor_id=user_id,
                project_id=project_b,
                name="b",
                scopes=("resources:read",),
                hours=8,
            ),
        )
        assert [
            item.token_id
            for item in await dispatch_browser(
                identity.query,
                credentials,
                SessionCredentials(first_session),
                ListPersonalTokensQuery(actor_id=user_id, project_id=project_a),
            )
        ] == [created_a.token_id]
        assert [
            item.token_id
            for item in await dispatch_browser(
                identity.query,
                credentials,
                SessionCredentials(second_session),
                ListPersonalTokensQuery(actor_id=user_id, project_id=project_b),
            )
        ] == [created_b.token_id]
        assert (
            await dispatch_browser(
                identity.query,
                credentials,
                SessionCredentials(outsider_session),
                ListPersonalTokensQuery(actor_id=other_user, project_id=project_a),
            )
            == ()
        )

        rotated, secret = await dispatch_browser(
            identity.execute,
            credentials,
            first_credentials(),
            RotatePersonalTokenCommand(actor_id=user_id, token_id=created_a.token_id),
        )
        assert secret
        assert rotated.token_id != created_a.token_id
        assert rotated.expires_at == created_a.expires_at
        assert rotated.scopes == created_a.scopes
        with Session(postgres_engine) as session:
            old = session.get(ApiAccessTokenRow, created_a.token_id)
            new = session.get(ApiAccessTokenRow, rotated.token_id)
            assert old is not None and old.revoked_at is not None
            assert new is not None and new.revoked_at is None
            assert new.expires_at == old.expires_at

        with Session(postgres_engine) as session, session.begin():
            current_session = session.scalar(
                select(SessionRow).where(SessionRow.token_digest == hasher.digest(first_session))
            )
            assert current_session is not None
            current_session.revoked_at = datetime.now(UTC)
            switched_session = session.scalar(
                select(SessionRow).where(SessionRow.token_digest == hasher.digest(second_session))
            )
            assert switched_session is not None
            switched_session.selected_project_id = project_a

        with pytest.raises(SessionAuthenticationRejected):
            await dispatch_browser(
                identity.execute,
                credentials,
                first_credentials(),
                RotatePersonalTokenCommand(actor_id=user_id, token_id=rotated.token_id),
            )
        with pytest.raises(SessionAuthenticationRejected):
            await dispatch_browser(
                identity.execute,
                credentials,
                second_credentials(),
                CreatePersonalTokenCommand(
                    actor_id=user_id,
                    project_id=project_b,
                    name="stale",
                    scopes=("resources:read",),
                    hours=8,
                ),
            )
        with Session(postgres_engine) as session:
            preserved = session.get(ApiAccessTokenRow, rotated.token_id)
            assert preserved is not None and preserved.revoked_at is None
        assert await dispatch_browser(
            identity.query,
            credentials,
            SessionCredentials(second_session),
            ListPersonalTokensQuery(actor_id=user_id, project_id=project_b),
        ) == (created_b,)

    async def exercise():
        container = BackendContainer(
            backend_settings, database_settings, engine=database
        ).combined()
        try:
            async with container() as scope:
                await use_module(
                    await scope.get(IdentityModule), await scope.get(RequestCredentials)
                )
        finally:
            await container.close()
            await database.dispose()

    asyncio.run(exercise())
