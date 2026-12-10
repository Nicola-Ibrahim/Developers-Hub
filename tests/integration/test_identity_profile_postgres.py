"""PostgreSQL integration coverage for self-service identity profile behavior."""

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_browser_identity_postgres import ORIGIN, PASSWORD, PEPPER, seed_user
from test_foundation_postgres import async_engine_for, dispatch_browser

from api.composition import make_api_container
from api.settings.config import APISettings
from backend_settings import BackendSettings
from identity.application.authentication.login.command import LoginCommand
from identity.application.profile.get_profile.query import GetProfileQuery
from identity.application.profile.update_profile.command import UpdateProfileCommand
from identity.contracts import IdentityFacade
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.infra.persistence.models.session import SessionRow
from identity.infra.persistence.models.user import InternalUserRow
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.db.settings import DatabaseSettings

pytestmark = pytest.mark.postgres


def test_profile_is_user_owned_and_csrf_failure_rolls_back(
    postgres_engine,
):
    first_user_id, _first_project_id, first_user_name = seed_user(postgres_engine)
    second_user_id, _second_project_id, second_user_name = seed_user(postgres_engine)
    database = async_engine_for(postgres_engine)
    backend_settings = BackendSettings(token_pepper=PEPPER)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost/devops_hub_test"
    )
    api_settings = APISettings(allowed_origins=(ORIGIN,), cookie_secure=False)

    async def exercise() -> None:
        container = make_api_container(
            backend_settings, database_settings, api_settings=api_settings, engine=database
        )
        try:
            async with container() as scope:
                identity = await scope.get(IdentityFacade)
                credentials = await scope.get(RequestCredentials)
                first_login_result = await identity.execute(
                    LoginCommand(user_name=first_user_name, password=PASSWORD)
                )
                assert first_login_result.is_ok
                first_login = first_login_result.value
                second_login_result = await identity.execute(
                    LoginCommand(user_name=second_user_name, password=PASSWORD)
                )
                assert second_login_result.is_ok
                second_login = second_login_result.value

                first_profile = await dispatch_browser(
                    identity.query,
                    credentials,
                    SessionCredentials(first_login.session_token),
                    GetProfileQuery(),
                )
                second_profile = await dispatch_browser(
                    identity.query,
                    credentials,
                    SessionCredentials(second_login.session_token),
                    GetProfileQuery(),
                )
                assert first_profile.user_id == first_user_id
                assert first_profile.user_name == first_user_name
                assert first_profile.display_name is None
                assert second_profile.user_id == second_user_id
                assert second_profile.user_name == second_user_name
                assert second_profile.display_name is None

                changed = await dispatch_browser(
                    identity.execute,
                    credentials,
                    SessionCredentials(
                        first_login.session_token,
                        csrf_token=first_login.csrf_token,
                        csrf_required=True,
                        lock_session=True,
                    ),
                    UpdateProfileCommand(display_name="First User Display"),
                )
                assert changed.display_name == "First User Display"
                second_profile_after_change = await dispatch_browser(
                    identity.query,
                    credentials,
                    SessionCredentials(second_login.session_token),
                    GetProfileQuery(),
                )
                assert second_profile_after_change.display_name is None

                with pytest.raises(SessionAuthenticationRejected):
                    await dispatch_browser(
                        identity.execute,
                        credentials,
                        SessionCredentials(
                            first_login.session_token,
                            csrf_token="invalid-csrf",
                            csrf_required=True,
                            lock_session=True,
                        ),
                        UpdateProfileCommand(display_name="Must Roll Back"),
                    )

                session = SessionCredentials(
                    first_login.session_token,
                    csrf_token=first_login.csrf_token,
                    csrf_required=True,
                    lock_session=True,
                )
                async with database.begin() as connection:
                    await connection.execute(
                        update(SessionRow)
                        .where(SessionRow.id == first_login.principal.session_id)
                        .values(revoked_at=datetime.now(UTC))
                    )
                with pytest.raises(SessionAuthenticationRejected):
                    await dispatch_browser(
                        identity.execute,
                        credentials,
                        session,
                        UpdateProfileCommand(display_name="Must Stay Revoked"),
                    )

                fresh_login_result = await identity.execute(
                    LoginCommand(user_name=first_user_name, password=PASSWORD)
                )
                assert fresh_login_result.is_ok
                fresh_login = fresh_login_result.value
                persisted = await dispatch_browser(
                    identity.query,
                    credentials,
                    SessionCredentials(fresh_login.session_token),
                    GetProfileQuery(),
                )
                assert persisted.display_name == "First User Display"
        finally:
            await container.close()
            await database.dispose()

    asyncio.run(exercise())

    with Session(postgres_engine) as session:
        assert session.get(InternalUserRow, first_user_id).display_name == "First User Display"
        assert session.get(InternalUserRow, second_user_id).display_name is None
