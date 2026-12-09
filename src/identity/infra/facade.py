"""Identity authentication and CQRS execution boundary."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from dishka import AsyncContainer, Scope

from identity.application.accounts.change_password.command import ChangePasswordCommand
from identity.application.accounts.change_password.handler import ChangePasswordHandler
from identity.application.accounts.complete_password_setup.command import (
    CompletePasswordSetupCommand,
)
from identity.application.accounts.complete_password_setup.handler import (
    CompletePasswordSetupHandler,
)
from identity.application.authentication.authenticate_session.handler import authenticate_session
from identity.application.authentication.authenticate_session.query import AuthenticateSessionQuery
from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.login.handler import LoginHandler
from identity.application.authentication.login.result import LoginRejected, LoginResult
from identity.application.interfaces.security import TokenHasher
from identity.application.interfaces.session_tokens import SessionTokenVerifier
from identity.application.shared.errors import IdentityUnavailable
from identity.application.shared.results import PasswordChanged, PasswordSetupCompleted
from identity.contracts import (
    AuthenticatedPrincipal,
)
from identity.contracts import (
    IdentityFacade as IdentityFacadeContract,
)
from identity.domain.errors import AuthenticationRejected, IdentityValidationError
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.records import AccountCredentials, SessionPrincipal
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
from shared.mediator import Command, HandlerRegistry, Mediator, Query
from shared.result import Result

ResultT = TypeVar("ResultT")
ActionResultT = TypeVar("ActionResultT")
_SYSTEM_SUBJECT = UUID(int=0)
_EXPECTED_ERRORS = (
    AuthenticationRejected,
    SessionAuthenticationRejected,
    IdentityValidationError,
    IdentityUnavailable,
    AuthorizationDenied,
    AuthorizationUnavailable,
)


class IdentityFacade(IdentityFacadeContract):
    def __init__(
        self, container: AsyncContainer, credentials: RequestCredentials, registry: HandlerRegistry
    ) -> None:
        self._container = container
        self._credentials = credentials
        self._registry = registry

    async def authenticate(
        self,
        session_token: str,
        *,
        project_id: UUID | None = None,
        csrf_token: str | None = None,
        mutate: bool = False,
    ) -> Result[AuthenticatedPrincipal]:
        query = AuthenticateSessionQuery(
            session_token=session_token,
            project_id=project_id,
            csrf_token=csrf_token,
            mutate=mutate,
        )
        result = await self.query(query)
        if result.is_fail:
            return Result.fail(result.failure.error, details=result.failure.details)
        principal = result.value
        return Result.ok(AuthenticatedPrincipal(principal.user_id, principal.session_id))

    async def execute(self, command: Command[ResultT]) -> Result[ResultT]:
        try:
            self._assert_registered(command, self._registry.commands)
            mode = getattr(type(command), "authorization_mode", "protected")
            if mode == "public":
                if isinstance(command, LoginCommand):
                    return Result.ok(cast(ResultT, await self._login(command)))
                if isinstance(command, CompletePasswordSetupCommand):
                    return Result.ok(cast(ResultT, await self._complete_password_setup(command)))
                raise AuthorizationDenied()
            if mode != "protected":
                raise AuthorizationDenied()
            credentials = self._session_credentials()
            if isinstance(command, ChangePasswordCommand):
                return Result.ok(cast(ResultT, await self._change_password(command, credentials)))
            return Result.ok(cast(ResultT, await self._run_authorized(command, credentials)))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def execute_internal(self, command: Command[ResultT]) -> Result[ResultT]:
        """Trusted administrative entry point; never exposed as an HTTP dependency."""
        try:
            self._assert_registered(command, self._registry.commands)
            if getattr(type(command), "authorization_mode", None) != "internal":
                raise AuthorizationDenied()
            async with self._container(scope=Scope.ACTION) as action:
                authorizer = await action.get(AuthorizationDecisionPort)
                unit = await action.get(SqlAlchemyUnitOfWork)
                mediator = Mediator(self._registry, action.get)

                async def run() -> ResultT:
                    await require_authorized(
                        authorizer,
                        command,
                        AuthorizationRequest(
                            _SYSTEM_SUBJECT,
                            "",
                            "system",
                            subject_type="system",
                        ),
                        AuthorizationDenied(),
                    )
                    return await mediator.execute(command)

                return Result.ok(await self._run_uow(unit, run))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def query(self, query: Query[ResultT]) -> Result[ResultT]:
        try:
            self._assert_registered(query, self._registry.queries)
            mode = getattr(type(query), "authorization_mode", "protected")
            if mode == "public" and isinstance(query, AuthenticateSessionQuery):
                verifier = await self._container.get(SessionTokenVerifier)
                if not verifier.verify(query.session_token):
                    raise SessionAuthenticationRejected()
                async with self._container(scope=Scope.ACTION) as action:
                    mediator = Mediator(self._registry, action.get)
                    unit = await action.get(SqlAlchemyUnitOfWork)
                    value = await self._run_uow(unit, lambda: mediator.query(query))
                return Result.ok(cast(ResultT, value))
            if mode != "protected":
                raise AuthorizationDenied()
            credentials = self._session_credentials()
            return Result.ok(cast(ResultT, await self._run_authorized(query, credentials)))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _run_authorized(
        self,
        operation: Command[ResultT] | Query[ResultT],
        credentials: SessionCredentials,
    ) -> ActionResultT:
        token = credentials.session_token
        if token is None:
            raise SessionAuthenticationRejected()
        verifier = await self._container.get(SessionTokenVerifier)
        if not verifier.verify(token):
            raise SessionAuthenticationRejected()
        async with self._container(scope=Scope.ACTION) as action:
            sessions = await action.get(SessionRepository)
            unit = await action.get(SqlAlchemyUnitOfWork)

            async def run() -> ActionResultT:
                principal = await self._authorize_in_action(
                    action,
                    sessions,
                    operation,
                    credentials,
                )
                authorized = self._with_trusted_actor(operation, principal)
                return await Mediator(self._registry, action.get).dispatch(
                    cast(Command[ActionResultT] | Query[ActionResultT], authorized)
                )

            return await self._run_uow(unit, run)

    async def _authorize_in_action(
        self,
        action: AsyncContainer,
        sessions: SessionRepository,
        operation: object,
        credentials: SessionCredentials,
    ) -> SessionPrincipal:
        if (
            getattr(operation, "session_token", credentials.session_token)
            != credentials.session_token
        ):
            raise SessionAuthenticationRejected()
        principal = await self._locked_principal(
            action,
            sessions,
            credentials,
            credentials.project_id,
        )
        actor_id = getattr(operation, "actor_id", None)
        if actor_id is not None and actor_id != principal.user_id:
            raise SessionAuthenticationRejected()
        project_id = getattr(operation, "project_id", None) or principal.project_id
        role = next(
            (
                membership.role
                for membership in principal.memberships
                if membership.project_id == project_id
            ),
            None,
        )
        resource_id = principal.session_id
        owner_id: UUID | None = principal.user_id
        target_exists = True
        targeted_session_id = getattr(operation, "session_id", None)
        if isinstance(targeted_session_id, UUID):
            resource_id = targeted_session_id
            owner_id, target_exists = await sessions.session_authority(targeted_session_id)
        authorizer = await action.get(AuthorizationDecisionPort)
        await require_authorized(
            authorizer,
            operation,
            AuthorizationRequest(
                subject_id=principal.user_id,
                action="",
                resource_kind=getattr(operation, "authorization_resource", "identity"),
                resource_id=resource_id,
                project_id=project_id,
                role=role,
                owner_id=owner_id,
                target_exists=target_exists,
                requested_project_id=project_id,
            ),
            AuthorizationDenied(),
        )
        return principal

    @staticmethod
    def _with_trusted_actor(operation: Any, principal: SessionPrincipal) -> Any:
        fields = getattr(type(operation), "model_fields", {})
        updates: dict[str, object] = {}
        if "actor_id" in fields:
            updates["actor_id"] = principal.user_id
        if "actor_name" in fields:
            updates["actor_name"] = principal.user_name
        if "current_session_id" in fields:
            updates["current_session_id"] = principal.session_id
        if "authenticated_session_id" in fields:
            updates["authenticated_session_id"] = principal.session_id
        return operation.model_copy(update=updates) if updates else operation

    async def _locked_principal(
        self,
        action: AsyncContainer,
        sessions: SessionRepository,
        credentials: SessionCredentials,
        project_id: UUID | None,
    ) -> SessionPrincipal:
        token = credentials.session_token
        if token is None:
            raise SessionAuthenticationRejected()
        hasher = await action.get(TokenHasher)
        return await authenticate_session(
            sessions,
            hasher,
            token,
            project_id,
            mutate=credentials.mutate,
            csrf_token=credentials.csrf_token,
            lock_for_mutation=credentials.mutate,
        )

    async def _login(self, command: LoginCommand) -> LoginResult:
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(LoginHandler)
            unit = await action.get(SqlAlchemyUnitOfWork)
            account = await self._run_uow(unit, lambda: handler.load_account(command.user_name))
            prepared = await handler.prepare_login(command, account)
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(LoginHandler)
            unit = await action.get(SqlAlchemyUnitOfWork)
            outcome = await self._run_uow(
                unit,
                lambda: handler.persist_login(
                    command, UserName(command.user_name).value, account, *prepared
                ),
            )
        if isinstance(outcome, LoginRejected):
            raise SessionAuthenticationRejected()
        return outcome

    async def _change_password(
        self, command: ChangePasswordCommand, credentials: SessionCredentials
    ) -> PasswordChanged:
        token = credentials.session_token
        verifier = await self._container.get(SessionTokenVerifier)
        if token is None or not verifier.verify(token):
            raise SessionAuthenticationRejected()
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(ChangePasswordHandler)
            unit = await action.get(SqlAlchemyUnitOfWork)
            sessions = await action.get(SessionRepository)
            authorized_command = command

            async def load_authorized_account() -> AccountCredentials | None:
                nonlocal authorized_command
                principal = await self._authorize_in_action(action, sessions, command, credentials)
                authorized_command = cast(
                    ChangePasswordCommand, self._with_trusted_actor(command, principal)
                )
                return await handler.load_account(authorized_command)

            account = await self._run_uow(unit, load_authorized_account)
            prepared = await handler.prepare_password_change(authorized_command, account)
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(ChangePasswordHandler)
            unit = await action.get(SqlAlchemyUnitOfWork)
            sessions = await action.get(SessionRepository)

            async def persist() -> PasswordChanged:
                await self._locked_principal(action, sessions, credentials, credentials.project_id)
                return await handler.persist_password_change(authorized_command, prepared)

            return await self._run_uow(unit, persist)

    async def _complete_password_setup(
        self, command: CompletePasswordSetupCommand
    ) -> PasswordSetupCompleted:
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(CompletePasswordSetupHandler)
            prepared = await handler.prepare(command)
            unit = await action.get(SqlAlchemyUnitOfWork)
            return await self._run_uow(unit, lambda: handler.persist(command, prepared))

    @staticmethod
    async def _run_uow(
        unit: SqlAlchemyUnitOfWork, action: Callable[[], Awaitable[ActionResultT]]
    ) -> ActionResultT:
        try:
            return await unit.run(action)
        except DatabaseUnavailable as error:
            raise IdentityUnavailable() from error

    def _session_credentials(self) -> SessionCredentials:
        if not isinstance(self._credentials.identity, SessionCredentials):
            raise SessionAuthenticationRejected()
        return self._credentials.identity

    @staticmethod
    def _assert_registered(
        command_or_query: object, registry: Mapping[type[Any], type[Any]]
    ) -> None:
        if type(command_or_query) not in registry:
            raise TypeError("Unsupported command or query")
