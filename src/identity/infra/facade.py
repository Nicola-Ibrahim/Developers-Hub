"""Identity authentication and CQRS execution boundary."""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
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
    IdentityAuthenticationRejected,
    IdentityServiceUnavailable,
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
        try:
            credentials = SessionCredentials(session_token, project_id, csrf_token, mutate)
            token = credentials.session_token
            if token is None:
                raise SessionAuthenticationRejected()
            verifier = await self._container.get(SessionTokenVerifier)
            if not verifier.verify(token):
                raise SessionAuthenticationRejected()
            query = AuthenticateSessionQuery(
                session_token=token,
                project_id=credentials.project_id,
                csrf_token=credentials.csrf_token if credentials.mutate else None,
            )
            principal = await self._run_action(
                lambda mediator: mediator.query(query),
                precondition=lambda action: self._revalidate_session(action, credentials),
            )
            return Result.ok(AuthenticatedPrincipal(principal.user_id, principal.session_id))
        except _EXPECTED_ERRORS as error:
            if isinstance(error, AuthenticationRejected):
                return Result.fail(IdentityAuthenticationRejected())
            if isinstance(error, IdentityUnavailable):
                return Result.fail(IdentityServiceUnavailable())
            return Result.fail(error)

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
            return Result.ok(
                await self._run_authorized(
                    command, credentials, lambda mediator: mediator.execute(command)
                )
            )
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
                        AuthorizationRequest(_SYSTEM_SUBJECT, "", "system"),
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
                credentials = SessionCredentials(
                    query.session_token,
                    query.project_id,
                    query.csrf_token,
                    query.csrf_token is not None,
                )
                token = credentials.session_token
                verifier = await self._container.get(SessionTokenVerifier)
                if token is None or not verifier.verify(token):
                    raise SessionAuthenticationRejected()
                value = await self._run_action(lambda mediator: mediator.query(query))
                return Result.ok(cast(ResultT, value))
            if mode != "protected":
                raise AuthorizationDenied()
            credentials = self._session_credentials()
            return Result.ok(
                await self._run_authorized(
                    query, credentials, lambda mediator: mediator.query(query)
                )
            )
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _run_authorized(
        self,
        operation: object,
        credentials: SessionCredentials,
        dispatch: Callable[[Mediator], Awaitable[ActionResultT]],
    ) -> ActionResultT:
        token = credentials.session_token
        if token is None:
            raise SessionAuthenticationRejected()
        verifier = await self._container.get(SessionTokenVerifier)
        if not verifier.verify(token):
            raise SessionAuthenticationRejected()
        hasher = await self._container.get(TokenHasher)
        session_digest = hasher.digest(token)
        csrf_digest = (
            hasher.digest(credentials.csrf_token)
            if credentials.mutate and credentials.csrf_token
            else None
        )
        async with self._container(scope=Scope.ACTION) as action:
            sessions = await action.get(SessionRepository)
            unit = await action.get(SqlAlchemyUnitOfWork)

            async def run() -> ActionResultT:
                await self._authorize_in_action(
                    action,
                    sessions,
                    operation,
                    credentials,
                    session_digest,
                    csrf_digest,
                )
                return await dispatch(Mediator(self._registry, action.get))

            return await self._run_uow(unit, run)

    async def _authorize_in_action(
        self,
        action: AsyncContainer,
        sessions: SessionRepository,
        operation: object,
        credentials: SessionCredentials,
        session_digest: str,
        csrf_digest: str | None,
    ) -> SessionPrincipal:
        if (
            getattr(operation, "session_token", credentials.session_token)
            != credentials.session_token
        ):
            raise SessionAuthenticationRejected()
        principal = await self._locked_principal(
            sessions,
            session_digest,
            csrf_digest,
            credentials.project_id,
            credentials.mutate,
        )
        if getattr(operation, "actor_id", principal.user_id) != principal.user_id:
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
        authorizer = await action.get(AuthorizationDecisionPort)
        await require_authorized(
            authorizer,
            operation,
            AuthorizationRequest(
                subject_id=principal.user_id,
                action="",
                resource_kind=getattr(operation, "authorization_resource", "identity"),
                resource_id=getattr(operation, "session_id", None),
                project_id=project_id,
                subject_project_id=project_id,
                role=role,
                owner_id=principal.user_id,
                target_exists=True,
                requested_project_id=project_id,
            ),
            AuthorizationDenied(),
        )
        return principal

    @staticmethod
    async def _locked_principal(
        sessions: SessionRepository,
        digest: str,
        csrf_digest: str | None,
        project_id: UUID | None,
        mutate: bool,
    ) -> SessionPrincipal:
        principal = await sessions.authorize_session_operation(
            digest, project_id, datetime.now(UTC), lock_for_mutation=mutate
        )
        if principal is None or (
            mutate
            and (csrf_digest is None or not await sessions.validate_csrf(digest, csrf_digest))
        ):
            raise SessionAuthenticationRejected()
        return principal

    async def _revalidate_session(
        self, action: AsyncContainer, credentials: SessionCredentials
    ) -> None:
        hasher = await action.get(TokenHasher)
        sessions = await action.get(SessionRepository)
        await self._locked_principal(
            sessions,
            hasher.digest(credentials.session_token or ""),
            hasher.digest(credentials.csrf_token) if credentials.csrf_token else None,
            credentials.project_id,
            credentials.mutate,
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
            hasher = await action.get(TokenHasher)
            sessions = await action.get(SessionRepository)
            digest = hasher.digest(credentials.session_token or "")
            csrf_digest = (
                hasher.digest(credentials.csrf_token)
                if credentials.mutate and credentials.csrf_token
                else None
            )

            async def load_authorized_account() -> AccountCredentials | None:
                await self._authorize_in_action(
                    action, sessions, command, credentials, digest, csrf_digest
                )
                return await handler.load_account(command)

            account = await self._run_uow(unit, load_authorized_account)
            prepared = await handler.prepare_password_change(command, account)
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(ChangePasswordHandler)
            unit = await action.get(SqlAlchemyUnitOfWork)

            async def persist() -> PasswordChanged:
                await self._revalidate_session(action, credentials)
                return await handler.persist_password_change(command, prepared)

            return await self._run_uow(unit, persist)

    async def _complete_password_setup(
        self, command: CompletePasswordSetupCommand
    ) -> PasswordSetupCompleted:
        async with self._container(scope=Scope.ACTION) as action:
            handler = await action.get(CompletePasswordSetupHandler)
            prepared = await handler.prepare(command)
            unit = await action.get(SqlAlchemyUnitOfWork)
            return await self._run_uow(unit, lambda: handler.persist(command, prepared))

    async def _run_action(
        self,
        dispatch: Callable[[Mediator], Awaitable[ActionResultT]],
        precondition: Callable[[AsyncContainer], Awaitable[None]] | None = None,
    ) -> ActionResultT:
        async with self._container(scope=Scope.ACTION) as action:
            mediator = Mediator(self._registry, action.get)
            unit = await action.get(SqlAlchemyUnitOfWork)

            async def run() -> ActionResultT:
                if precondition is not None:
                    await precondition(action)
                return await dispatch(mediator)

            return await self._run_uow(unit, run)

    @staticmethod
    async def _run_uow(
        unit: SqlAlchemyUnitOfWork, action: Callable[[], Awaitable[ActionResultT]]
    ) -> ActionResultT:
        try:
            return await unit.run(action, lambda result: result)
        except DatabaseUnavailable as error:
            raise IdentityUnavailable() from error

    def _session_credentials(self) -> SessionCredentials:
        if not isinstance(self._credentials.identity, SessionCredentials):
            raise SessionAuthenticationRejected()
        return self._credentials.identity

    @staticmethod
    def _assert_registered(message: object, registry: Mapping[type[Any], type[Any]]) -> None:
        if type(message) not in registry:
            raise TypeError("Unsupported command or query")
