"""Explicit Identity command/query registration and application dispatch."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TypeVar, cast
from uuid import UUID

from dishka import AsyncContainer, Scope

from identity import application as identity_application
from identity.application.accounts.change_password.command import ChangePasswordCommand
from identity.application.accounts.change_password.handler import ChangePasswordHandler
from identity.application.accounts.complete_password_setup.command import (
    CompletePasswordSetupCommand,
)
from identity.application.accounts.complete_password_setup.handler import (
    CompletePasswordSetupHandler,
)
from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.accounts.set_user_status.command import SetUserStatusCommand
from identity.application.accounts.start_password_setup.command import StartPasswordSetupCommand
from identity.application.api_tokens.authenticate_api_token.query import AuthenticateApiTokenQuery
from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.list_personal_tokens.query import ListPersonalTokensQuery
from identity.application.api_tokens.revoke_api_token.command import RevokeApiTokenCommand
from identity.application.api_tokens.revoke_personal_token.command import RevokePersonalTokenCommand
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.authentication.authenticate_session.query import (
    AuthenticateSessionQuery,
)
from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.login.handler import LoginHandler
from identity.application.authentication.login.result import LoginRejected, LoginResult
from identity.application.interfaces.dispatch import ActionPrecondition
from identity.application.interfaces.dispatch import IdentityModule as IdentityModuleContract
from identity.application.interfaces.security import TokenHasher
from identity.application.profile.read_profile.query import ProfileQuery
from identity.application.profile.security_history.query import SecurityHistoryQuery
from identity.application.profile.update_profile.command import UpdateProfileCommand
from identity.application.sessions.revoke_session.command import RevokeSessionCommand
from identity.application.sessions.rotate_csrf.command import RotateCsrfCommand
from identity.application.sessions.select_active_project.command import (
    SelectActiveProjectCommand,
)
from identity.application.shared.errors import IdentityUnavailable
from identity.application.shared.results import PasswordChanged, PasswordSetupCompleted
from identity.domain.errors import AuthenticationRejected, IdentityValidationError
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.records import SessionPrincipal
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.domain.value_objects.user_name import UserName
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.authorization.dispatch import require_authorized
from shared.authorization.interfaces import (
    AuthorizationDecisionPort,
    AuthorizationDenied,
    AuthorizationUnavailable,
)
from shared.authorization.models import AuthorizationRequest
from shared.db.unit_of_work import DatabaseUnavailable, SqlAlchemyUnitOfWork
from shared.mediator import Command, HandlerInspector, Mediator, Query
from shared.result import Result

ResultT = TypeVar("ResultT")
UnitValueT = TypeVar("UnitValueT")
_SYSTEM_SUBJECT = UUID("00000000-0000-0000-0000-000000000000")
_SYSTEM_COMMANDS = (
    CreateUserCommand,
    SetUserStatusCommand,
    StartPasswordSetupCommand,
    RevokeApiTokenCommand,
)

_EXPECTED_ERRORS = (
    AuthenticationRejected,
    IdentityValidationError,
    IdentityUnavailable,
    AuthorizationDenied,
    AuthorizationUnavailable,
)

IDENTITY_HANDLER_REGISTRY = HandlerInspector.inspect(identity_application)


class IdentityModule(IdentityModuleContract):
    """Route Identity commands and queries and secure browser operations internally."""

    def __init__(self, container: AsyncContainer, credentials: RequestCredentials) -> None:
        self._container = container
        self._credentials = credentials
        self._mediator = Mediator(IDENTITY_HANDLER_REGISTRY, container.get)

    async def execute(self, command: Command[ResultT]) -> Result[ResultT]:
        try:
            return Result.ok(await self._execute(command))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _execute(self, command: Command[ResultT]) -> ResultT:
        if type(command) not in IDENTITY_HANDLER_REGISTRY.commands:
            return await self._mediator.execute(command)
        if isinstance(command, _SYSTEM_COMMANDS):
            return cast(ResultT, await self._execute_system(command))
        if isinstance(command, LoginCommand):
            return cast(ResultT, await self._login(command))
        if isinstance(command, CompletePasswordSetupCommand):
            return cast(ResultT, await self._complete_password_setup(command))
        precondition = await self._precondition(command)
        if isinstance(command, ChangePasswordCommand):
            return cast(ResultT, await self._change_password(command, precondition))
        return await self._dispatch_action(lambda mediator: mediator.execute(command), precondition)

    async def _execute_system(self, command: Command[ResultT]) -> ResultT:
        action = getattr(command, "authorization_action", None)
        if not isinstance(action, str):
            raise TypeError("System commands must declare an authorization action")
        resource_id = getattr(command, "token_id", None)
        facts = AuthorizationRequest(
            subject_id=_SYSTEM_SUBJECT,
            action=action,
            resource_kind="system",
            resource_id=resource_id,
            role="system",
        )
        authorizer = await self._container.get(AuthorizationDecisionPort)
        await require_authorized(authorizer, command, facts, AuthorizationDenied())
        return await self._dispatch_action(lambda mediator: mediator.execute(command))

    async def _login(self, command: LoginCommand) -> LoginResult:
        # Commit the credential read before running an expensive password check.
        async with self._container(scope=Scope.ACTION) as read_container:
            handler = await read_container.get(LoginHandler)
            unit = await read_container.get(SqlAlchemyUnitOfWork)
            account = await self._run_uow(unit, lambda: handler.load_account(command.user_name))
            prepared = await handler.prepare_login(command, account)
        # Re-read/lock and compare credential_version before any session is persisted.
        async with self._container(scope=Scope.ACTION) as write_container:
            handler = await write_container.get(LoginHandler)
            unit = await write_container.get(SqlAlchemyUnitOfWork)
            outcome = await self._run_uow(
                unit,
                lambda: handler.persist_login(
                    command, UserName(command.user_name).value, account, *prepared
                ),
            )
        if isinstance(outcome, LoginRejected):
            # The rejected attempt and its audit/throttle changes are committed before translating
            # the outcome to the public authentication failure.
            raise SessionAuthenticationRejected()
        return outcome

    async def _change_password(
        self, command: ChangePasswordCommand, precondition: ActionPrecondition
    ) -> PasswordChanged:
        async with self._container(scope=Scope.ACTION) as read_container:
            handler = await read_container.get(ChangePasswordHandler)
            unit = await read_container.get(SqlAlchemyUnitOfWork)
            account = await self._run_uow(unit, lambda: handler.load_account(command))
            prepared = await handler.prepare_password_change(command, account)
        async with self._container(scope=Scope.ACTION) as write_container:
            handler = await write_container.get(ChangePasswordHandler)
            unit = await write_container.get(SqlAlchemyUnitOfWork)

            async def persist() -> PasswordChanged:
                await self._run_precondition(write_container, precondition)
                return await handler.persist_password_change(command, prepared)

            return await self._run_uow(unit, persist)

    async def _complete_password_setup(
        self, command: CompletePasswordSetupCommand
    ) -> PasswordSetupCompleted:
        async with self._container(scope=Scope.ACTION) as action_container:
            handler = await action_container.get(CompletePasswordSetupHandler)
            prepared = await handler.prepare(command)
            unit = await action_container.get(SqlAlchemyUnitOfWork)
            return await self._run_uow(unit, lambda: handler.persist(command, prepared))

    @staticmethod
    async def _run_uow(
        unit: SqlAlchemyUnitOfWork,
        action: Callable[[], Awaitable[UnitValueT]],
    ) -> UnitValueT:
        try:
            return await unit.run(action, lambda value: value)
        except DatabaseUnavailable as error:
            raise IdentityUnavailable() from error

    @staticmethod
    async def _run_precondition(
        container: AsyncContainer, precondition: ActionPrecondition
    ) -> None:
        sessions = await container.get(SessionRepository)
        tokens = await container.get(ApiTokenRepository)
        await precondition(sessions, tokens)

    async def query(self, query: Query[ResultT]) -> Result[ResultT]:
        try:
            return Result.ok(await self._query(query))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _query(self, query: Query[ResultT]) -> ResultT:
        if type(query) not in IDENTITY_HANDLER_REGISTRY.queries:
            return await self._mediator.query(query)
        if isinstance(query, AuthenticateApiTokenQuery):
            if query.token is not None and query.token != self._credentials.identity:
                raise AuthenticationRejected()
            return cast(
                ResultT, await self._dispatch_action(lambda mediator: mediator.query(query))
            )
        if isinstance(query, AuthenticateSessionQuery):
            identity = self._session_credentials()
            if query.session_token != identity.session_token or (
                query.csrf_token is not None and query.csrf_token != identity.csrf_token
            ):
                raise SessionAuthenticationRejected()
            return cast(
                ResultT, await self._dispatch_action(lambda mediator: mediator.query(query))
            )
        return await self._dispatch_action(
            lambda mediator: mediator.query(query), await self._precondition(query)
        )

    async def _precondition(self, command_or_query: object) -> ActionPrecondition:
        credentials = self._session_credentials()
        token = credentials.session_token
        if token is None:
            raise SessionAuthenticationRejected()
        if getattr(command_or_query, "session_token", token) != token:
            raise SessionAuthenticationRejected()
        hasher = await self._container.get(TokenHasher)
        digest = hasher.digest(token)
        verify_csrf = isinstance(command_or_query, Command) and not isinstance(
            command_or_query, RotateCsrfCommand
        )
        csrf_digest = (
            hasher.digest(credentials.csrf_token)
            if verify_csrf and credentials.csrf_token
            else None
        )

        async def check(
            sessions: SessionRepository, tokens: ApiTokenRepository | None
        ) -> SessionPrincipal:
            token_id = None
            target = None
            if isinstance(
                command_or_query, RotatePersonalTokenCommand | RevokePersonalTokenCommand
            ):
                token_id = command_or_query.token_id
                if tokens is None:
                    raise SessionAuthenticationRejected()
                # The token row must be acquired before session authentication locks the user.
                target = await tokens.lock_personal_token(
                    token_id, user_id=command_or_query.actor_id
                )
            principal = await sessions.authorize_session_operation(
                digest,
                credentials.project_id,
                datetime.now(UTC),
                lock_for_mutation=verify_csrf,
            )
            if principal is None or (
                verify_csrf
                and (csrf_digest is None or not await sessions.validate_csrf(digest, csrf_digest))
            ):
                raise SessionAuthenticationRejected()
            if getattr(command_or_query, "actor_id", principal.user_id) != principal.user_id:
                raise SessionAuthenticationRejected()

            kind = "session"
            owner_id: UUID | None = principal.user_id
            resource_id = token_id
            project_id = principal.project_id
            role = principal.role
            denied = AuthorizationDenied()
            if isinstance(
                command_or_query, ProfileQuery | SecurityHistoryQuery | UpdateProfileCommand
            ):
                kind = "profile"
            if isinstance(
                command_or_query,
                CreatePersonalTokenCommand
                | ListPersonalTokensQuery
                | RotatePersonalTokenCommand
                | RevokePersonalTokenCommand,
            ):
                kind = "token"
            if token_id is not None:
                owner_id = target.user_id if target is not None else None
                if owner_id != principal.user_id:
                    denied = AuthorizationDenied(404, "not_found", "Token not found")
            if (
                isinstance(command_or_query, CreatePersonalTokenCommand)
                and command_or_query.project_id != project_id
            ):
                raise SessionAuthenticationRejected()
            if isinstance(command_or_query, RevokeSessionCommand):
                resource_id = command_or_query.session_id
            if isinstance(command_or_query, SelectActiveProjectCommand):
                project_id = command_or_query.project_id
                membership = next(
                    (item for item in principal.memberships if item.project_id == project_id), None
                )
                if membership is None:
                    raise SessionAuthenticationRejected()
                role = membership.role

            authorizer = await self._container.get(AuthorizationDecisionPort)
            await require_authorized(
                authorizer,
                command_or_query,
                AuthorizationRequest(
                    principal.user_id,
                    "",
                    kind,
                    resource_id,
                    project_id,
                    project_id,
                    role,
                    tuple(principal.scopes),
                    owner_id,
                ),
                denied,
            )
            return principal

        return check

    def _session_credentials(self) -> SessionCredentials:
        identity = self._credentials.identity
        if not isinstance(identity, SessionCredentials):
            raise SessionAuthenticationRejected()
        return identity

    async def _dispatch_action(
        self,
        dispatch: Callable[[Mediator], Awaitable[ResultT]],
        precondition: ActionPrecondition | None = None,
    ) -> ResultT:
        async with self._container(scope=Scope.ACTION) as action_container:
            mediator = Mediator(
                IDENTITY_HANDLER_REGISTRY,
                action_container.get,
            )
            unit = await action_container.get(SqlAlchemyUnitOfWork)

            async def run() -> ResultT:
                if precondition is not None:
                    sessions = await action_container.get(SessionRepository)
                    tokens = await action_container.get(ApiTokenRepository)
                    await precondition(sessions, tokens)
                return await dispatch(mediator)

            try:
                return await unit.run(run, lambda result: result)
            except DatabaseUnavailable as error:
                raise IdentityUnavailable() from error
