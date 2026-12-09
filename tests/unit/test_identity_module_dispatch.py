"""Identity CQRS declarations are explicit and token-free."""

import asyncio

import pytest
from handler_registries import IDENTITY_HANDLERS

from identity.application import __name__ as identity_application_package
from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.authentication.login.command import LoginCommand
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.infra.facade import IdentityFacade
from shared.authorization.credentials import RequestCredentials
from shared.authorization.dispatch import authorization_action_for
from shared.authorization.interfaces import AuthorizationDenied
from shared.mediator import HandlerDiscovery


def test_identity_discovery_registers_all_current_messages_and_modes() -> None:
    import importlib

    application = importlib.import_module(identity_application_package)
    registry = HandlerDiscovery.discover(application)
    assert registry.commands == IDENTITY_HANDLERS.commands
    assert registry.queries == IDENTITY_HANDLERS.queries
    messages = (*registry.commands, *registry.queries)
    assert all(
        message.authorization_mode in {"public", "protected", "internal"} for message in messages
    )
    assert all(
        message.authorization_mode == "public" or authorization_action_for(message)
        for message in messages
    )
    assert not any("token" in message.__name__.lower() for message in messages)


def test_actions_are_declared_on_messages_without_a_fallback_map() -> None:
    assert authorization_action_for(RevokeSessionCommand) == "identity.sessions.revoke"
    with pytest.raises(ValueError, match="No stable authorization action"):
        authorization_action_for(object())


def test_public_authentication_messages_are_explicit() -> None:
    assert LoginCommand.authorization_mode == "public"
    assert AuthenticateSessionQuery.authorization_mode == "public"


def test_internal_command_cannot_enter_through_ordinary_identity_execution() -> None:
    class Container:
        async def get(self, _key):
            raise AssertionError("internal command must be rejected before dependency resolution")

    facade = IdentityFacade(Container(), RequestCredentials(), IDENTITY_HANDLERS)
    result = asyncio.run(facade.execute(CreateUserCommand(user_name="alice", password="safe")))
    assert result.is_fail
    assert isinstance(result.failure.error, AuthorizationDenied)
