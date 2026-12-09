"""Identity message registration and lazy handler resolution."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.application.accounts.change_password.command import ChangePasswordCommand
from identity.application.accounts.complete_password_setup.command import (
    CompletePasswordSetupCommand,
)
from identity.application.accounts.complete_password_setup.handler import (
    CompletePasswordSetupHandler,
)
from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.accounts.create_user.handler import CreateUserHandler
from identity.application.accounts.set_user_status.command import SetUserStatusCommand
from identity.application.accounts.start_password_setup.command import StartPasswordSetupCommand
from identity.application.api_tokens.authenticate_api_token.handler import (
    AuthenticateApiTokenHandler,
)
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.list_personal_tokens.query import ListPersonalTokensQuery
from identity.application.api_tokens.revoke_api_token.command import RevokeApiTokenCommand
from identity.application.api_tokens.revoke_personal_token.command import RevokePersonalTokenCommand
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.login.handler import LoginHandler
from identity.application.authentication.login.result import LoginRejected
from identity.application.authentication.logout.command import LogoutCommand
from identity.application.authentication.logout.handler import LogoutHandler
from identity.application.interfaces.security import TokenHasher
from identity.application.profile.read_profile.query import ProfileQuery
from identity.application.profile.security_history.query import SecurityHistoryQuery
from identity.application.profile.update_profile.command import UpdateProfileCommand
from identity.application.sessions.list_sessions.query import ListSessionsQuery
from identity.application.sessions.revoke_all_sessions.command import RevokeAllSessionsCommand
from identity.application.sessions.revoke_all_sessions.handler import RevokeAllSessionsHandler
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.application.sessions.revoke_session.handler import RevokeSessionHandler
from identity.application.sessions.rotate_csrf.command import RotateCsrfCommand
from identity.application.sessions.select_active_project.command import (
    SelectActiveProjectCommand,
)
from identity.domain.aggregates.api_token import ApiTokenAuthenticationDetails
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.records import SessionPrincipal
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.infra.module import (
    IDENTITY_HANDLER_REGISTRY,
    IdentityModule,
)
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.authorization.interfaces import (
    AuthorizationDecisionPort,
    AuthorizationDenied,
    AuthorizationUnavailable,
)
from shared.authorization.models import AuthorizationDecision
from shared.db.unit_of_work import SqlAlchemyUnitOfWork
from shared.mediator import HandlerRegistry, RegistrationError, UnsupportedCommandOrQuery


def test_identity_messages_have_explicit_complete_registrations() -> None:
    assert (
        IDENTITY_HANDLER_REGISTRY.queries[AuthenticateApiTokenQuery] is AuthenticateApiTokenHandler
    )
    assert IDENTITY_HANDLER_REGISTRY.commands[LoginCommand] is LoginHandler
    assert IDENTITY_HANDLER_REGISTRY.commands[LogoutCommand] is LogoutHandler
    assert IDENTITY_HANDLER_REGISTRY.commands[RevokeAllSessionsCommand] is RevokeAllSessionsHandler
    assert IDENTITY_HANDLER_REGISTRY.commands[RevokeSessionCommand] is RevokeSessionHandler
    assert set(IDENTITY_HANDLER_REGISTRY.commands) == {
        LoginCommand,
        RotateCsrfCommand,
        SelectActiveProjectCommand,
        LogoutCommand,
        RevokeAllSessionsCommand,
        RevokeSessionCommand,
        ChangePasswordCommand,
        UpdateProfileCommand,
        CreatePersonalTokenCommand,
        RotatePersonalTokenCommand,
        RevokePersonalTokenCommand,
        CompletePasswordSetupCommand,
        CreateUserCommand,
        SetUserStatusCommand,
        StartPasswordSetupCommand,
        RevokeApiTokenCommand,
    }
    assert set(IDENTITY_HANDLER_REGISTRY.queries) == {
        AuthenticateApiTokenQuery,
        AuthenticateSessionQuery,
        ListSessionsQuery,
        ProfileQuery,
        SecurityHistoryQuery,
        ListPersonalTokensQuery,
    }
    assert (
        IDENTITY_HANDLER_REGISTRY.commands[CompletePasswordSetupCommand]
        is CompletePasswordSetupHandler
    )


def test_identity_registry_rejects_incomplete_or_ambiguous_bindings() -> None:
    with pytest.raises(RegistrationError, match="more than one"):
        HandlerRegistry(
            commands=[(LoginCommand, LoginHandler)] * 2,
            queries=[],
        )
    with pytest.raises(RegistrationError, match="required command or query"):
        HandlerRegistry(commands=[], queries=[]).require_commands_and_queries([LoginCommand])


def test_identity_dispatch_resolves_only_selected_handler() -> None:
    from dishka import Scope

    scopes = []
    resolved: list[type[object]] = []
    committed = []

    class SelectedHandler:
        async def load_account(self, user_name):
            return None

        async def prepare_login(self, command, account):
            return False, None

        async def persist_login(self, command, name, account, accepted, replacement_hash):
            return LoginRejected()

    instances = {LoginHandler: SelectedHandler()}

    class ActionContainer:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, handler: type[object], component: str | None = None) -> object:
            resolved.append(handler)
            if handler is SqlAlchemyUnitOfWork:

                class Unit:
                    async def run(self, action, materialize):
                        value = materialize(await action())
                        committed.append(value)
                        return value

                return Unit()
            return instances[handler]

    class Container:
        async def get(self, handler: type[object]) -> object:
            raise AssertionError(f"request handler resolved outside action scope: {handler}")

        def __call__(self, *, scope: Scope) -> ActionContainer:
            assert scope is Scope.ACTION
            scopes.append(scope)
            return ActionContainer()

    class UnknownQuery:
        pass

    async def run() -> None:
        dispatcher = IdentityModule(Container(), RequestCredentials())
        command = LoginCommand(user_name="alice", password="secret", project_id=None)
        result = await dispatcher.execute(command)
        assert result.is_fail
        assert isinstance(result.failure.error, SessionAuthenticationRejected)
        assert committed == [None, LoginRejected()]
        assert resolved == [LoginHandler, SqlAlchemyUnitOfWork, LoginHandler, SqlAlchemyUnitOfWork]
        with pytest.raises(UnsupportedCommandOrQuery, match="Unsupported query"):
            await dispatcher.query(UnknownQuery())
        assert resolved == [LoginHandler, SqlAlchemyUnitOfWork, LoginHandler, SqlAlchemyUnitOfWork]

    asyncio.run(run())


@pytest.mark.parametrize("allowed", [True, False])
def test_internal_identity_commands_use_trusted_opa_dispatch(allowed: bool) -> None:
    from dishka import Scope

    authorization_requests = []
    handler_calls = []

    class Authorizer:
        async def evaluate(self, request):
            authorization_requests.append(request)
            return AuthorizationDecision(allowed, "test")

    class Handler:
        async def execute(self, command):
            handler_calls.append(command)
            return object()

    class ActionContainer:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, handler_type, component=None):
            if handler_type is SqlAlchemyUnitOfWork:

                class Unit:
                    async def run(self, action, materialize):
                        return materialize(await action())

                return Unit()
            assert handler_type is CreateUserHandler
            return Handler()

    class Container:
        async def get(self, handler_type):
            assert handler_type is AuthorizationDecisionPort
            return Authorizer()

        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return ActionContainer()

    async def run():
        module = IdentityModule(Container(), RequestCredentials())
        result = await module.execute(CreateUserCommand(user_name="alice", password="secret"))
        assert result.is_ok is allowed
        assert len(authorization_requests) == 1
        request = authorization_requests[0]
        assert request.action == "identity.users.create"
        assert request.resource_kind == "system"
        assert request.role == "system"
        assert len(handler_calls) == int(allowed)

    asyncio.run(run())


def test_logout_dispatch_resolves_from_fresh_action_scope() -> None:
    from dishka import Scope

    scopes = []
    resolutions = []
    events = []
    authorization_calls = []
    principal = SessionPrincipal(uuid4(), "alice", uuid4(), None, None, None, (), (), "csrf")
    credentials = RequestCredentials(SessionCredentials("token", csrf_token="csrf"))

    class Sessions:
        async def authorize_session_operation(self, *_args, **_kwargs):
            return principal

        async def validate_csrf(self, *_args):
            return True

    class Hasher:
        digest = staticmethod(str)

    class Authorizer:
        async def evaluate(self, request):
            authorization_calls.append(request)
            return AuthorizationDecision(True, "test")

    class LogoutActionHandler:
        async def execute(self, command: LogoutCommand) -> None:
            return None

    class ActionContainer:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, handler: type[object], component: str | None = None) -> object:
            resolutions.append((handler, component))
            if handler is SqlAlchemyUnitOfWork:

                class Unit:
                    async def run(self, action, materialize):
                        result = await action()
                        events.append("commit")
                        return materialize(result)

                return Unit()
            if handler is SessionRepository:
                return Sessions()
            return LogoutActionHandler()

    class Container:
        async def get(self, handler: type[object]) -> object:
            if handler is TokenHasher:
                return Hasher()
            if handler is AuthorizationDecisionPort:
                return Authorizer()
            raise AssertionError(f"non-action handler requested: {handler}")

        def __call__(self, *, scope: Scope) -> ActionContainer:
            scopes.append(scope)
            return ActionContainer()

    async def run() -> None:
        dispatcher = IdentityModule(Container(), credentials)
        for _ in range(2):
            result = await dispatcher.execute(LogoutCommand(session_token="token"))
            assert result.is_ok and result.value is None

    asyncio.run(run())
    assert scopes == [Scope.ACTION, Scope.ACTION]
    assert resolutions.count((SqlAlchemyUnitOfWork, None)) == 2
    assert resolutions.count((LogoutHandler, None)) == 2
    assert len(authorization_calls) == 2
    assert authorization_calls[0].action == "identity.sessions.logout"
    assert events == ["commit", "commit"]


@pytest.mark.parametrize("unavailable", [False, True])
def test_dispatch_denies_before_handler_and_evaluates_policy_once(unavailable: bool) -> None:
    from dishka import Scope

    from identity.domain.interfaces.api_token_repository import ApiTokenRepository
    from identity.domain.interfaces.session_repository import SessionRepository

    principal = SessionPrincipal(uuid4(), "alice", uuid4(), None, None, None, (), (), "csrf")
    credentials = RequestCredentials(SessionCredentials("token", csrf_token="csrf"))

    class Sessions:
        async def authorize_session_operation(self, *_args, **_kwargs):
            return principal

        async def validate_csrf(self, *_args):
            return True

    class Hasher:
        digest = staticmethod(str)

    policy_calls = []
    handler_calls = []

    class Policy:
        async def evaluate(self, request):
            policy_calls.append(request)
            if unavailable:
                raise AuthorizationUnavailable()
            from shared.authorization.models import AuthorizationDecision

            return AuthorizationDecision(False, "test")

    class ActionContainer:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, handler, component=None):
            if handler is SqlAlchemyUnitOfWork:

                class Unit:
                    async def run(self, action, materialize):
                        return materialize(await action())

                return Unit()
            if handler is SessionRepository:
                return Sessions()
            if handler is ApiTokenRepository:
                return object()
            if handler is LogoutHandler:

                class Handler:
                    async def execute(self, command):
                        handler_calls.append(command)

                return Handler()
            raise AssertionError(handler)

    class Container:
        async def get(self, dependency):
            if dependency is TokenHasher:
                return Hasher()
            assert dependency is AuthorizationDecisionPort
            return Policy()

        def __call__(self, *, scope):
            assert scope is Scope.ACTION
            return ActionContainer()

    dispatcher = IdentityModule(Container(), credentials)
    result = asyncio.run(dispatcher.execute(LogoutCommand(session_token="token")))
    assert result.is_fail
    assert isinstance(
        result.failure.error, AuthorizationUnavailable if unavailable else AuthorizationDenied
    )
    assert len(policy_calls) == 1
    assert policy_calls[0].action == "identity.sessions.logout"
    assert handler_calls == []


def test_bearer_query_uses_its_own_transaction_and_leaves_platform_unit_unused() -> None:
    now = datetime.now(UTC)
    events: list[str] = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def begin(self):
            events.append("begin")

        async def commit(self):
            events.append("commit")

        async def rollback(self):
            events.append("rollback")

        async def close(self):
            events.append("close")

    class Repository:
        def __init__(self, session):
            assert isinstance(session, Session)

        async def find_token_credential(self, digest):
            assert digest == "digest"
            return ApiTokenAuthenticationDetails(
                uuid4(),
                uuid4(),
                uuid4(),
                "developer",
                ("resources:read",),
                True,
                now + timedelta(hours=1),
                None,
            )

    class Hasher:
        def digest(self, token):
            return "digest"

    platform_unit = SqlAlchemyUnitOfWork(Session())
    operation = AuthenticateApiTokenHandler(
        Repository(Session()),
        Hasher(),
    )

    async def run() -> None:
        principal = await operation.execute(AuthenticateApiTokenQuery(token="t" * 43))
        assert principal.role == "developer"

    asyncio.run(run())
    assert events == []
    assert platform_unit._used is False
