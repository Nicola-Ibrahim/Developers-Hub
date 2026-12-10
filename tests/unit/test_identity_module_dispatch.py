"""Identity CQRS discovery and trusted dispatch declarations."""

import asyncio
import importlib
from uuid import uuid4

import pytest
from dishka import Scope
from handler_registries import IDENTITY_HANDLERS

from api.composition import make_api_container
from api.settings.config import APISettings
from backend_settings import BackendSettings
from identity.application import __name__ as identity_application_package
from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.authentication.login.command import LoginCommand
from identity.application.profile.get_profile.handler import GetProfileHandler
from identity.application.profile.get_profile.query import GetProfileQuery
from identity.application.sessions.list_sessions.query import ListSessionsQuery
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.contracts import AuthenticatedPrincipal
from identity.infra.facade import IdentityFacade
from shared.authorization.credentials import RequestCredentials
from shared.authorization.dispatch import authorization_action_for
from shared.authorization.interfaces import AuthorizationDenied
from shared.db.settings import DatabaseSettings
from shared.mediator import HandlerDiscovery


def test_identity_discovery_contains_only_business_cqrs_types() -> None:
    registry = HandlerDiscovery.discover(importlib.import_module(identity_application_package))
    assert registry.commands == IDENTITY_HANDLERS.commands
    assert registry.queries == IDENTITY_HANDLERS.queries
    cqrs_types = (*registry.commands, *registry.queries)
    assert all(
        command_or_query.authorization_mode in {"public", "protected", "internal"}
        for command_or_query in cqrs_types
    )
    assert all(
        command_or_query.authorization_mode == "public"
        or authorization_action_for(command_or_query)
        for command_or_query in cqrs_types
    )
    assert set(registry.queries) == {GetProfileQuery, ListSessionsQuery}
    assert not any(
        "AuthenticateSession" in command_or_query.__name__ for command_or_query in cqrs_types
    )


def test_business_action_ids_and_public_classification_are_explicit() -> None:
    assert authorization_action_for(RevokeSessionCommand) == "identity.sessions.revoke"
    assert LoginCommand.authorization_mode == "public"
    assert GetProfileQuery.authorization_action == "identity.profile.get"
    with pytest.raises(ValueError, match="No stable authorization action"):
        authorization_action_for(object())


def test_internal_command_cannot_enter_ordinary_identity_execution() -> None:
    class Container:
        async def get(self, _key):
            raise AssertionError("internal command must be rejected before dependency resolution")

    facade = IdentityFacade(Container(), RequestCredentials(), IDENTITY_HANDLERS)
    result = asyncio.run(
        facade.execute(CreateUserCommand(user_name="alice", password="safe-password"))
    )
    assert result.is_fail
    assert isinstance(result.failure.error, AuthorizationDenied)


def test_authenticated_principal_is_action_context_and_does_not_leak_between_actions():
    backend = BackendSettings(
        environment="test",
        token_pepper="unit-test-context-pepper-" * 2,
        resource_key_id="test",
        docker_url="unix:///tmp/docker.sock",
        postgres_image="postgres:16",
        advertised_host="localhost",
        local_provider_enabled=False,
        opa_url="http://localhost:8181",
        github_api_url="https://api.github.com",
    )
    database = DatabaseSettings(
        database_url="postgresql+psycopg://localhost/test",
        database_connect_timeout=1,
        database_pool_size=2,
        database_max_overflow=1,
        database_pool_timeout=1,
        database_pool_recycle_seconds=1,
    )
    api = APISettings(
        title="test",
        version="0",
        description="",
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        allowed_origins=("http://localhost",),
        trusted_hosts=(),
        cookie_secure=False,
    )
    container = make_api_container(backend, database, api_settings=api)

    async def verify() -> None:
        first = AuthenticatedPrincipal(uuid4(), uuid4())
        second = AuthenticatedPrincipal(uuid4(), uuid4())
        async with container() as request_scope:
            async with request_scope(
                context={AuthenticatedPrincipal: first}, scope=Scope.ACTION
            ) as first_action:
                first_handler = await first_action.get(GetProfileHandler)
                assert first_handler.principal is first
            async with request_scope(
                context={AuthenticatedPrincipal: second}, scope=Scope.ACTION
            ) as second_action:
                second_handler = await second_action.get(GetProfileHandler)
                assert second_handler.principal is second

    try:
        asyncio.run(verify())
    finally:
        asyncio.run(container.close())
