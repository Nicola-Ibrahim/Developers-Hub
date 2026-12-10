"""Hub request boundary: Identity authentication, OPA, ACTION transaction, Mediator."""

from collections.abc import Awaitable, Callable
from typing import Any, TypeVar, cast
from uuid import UUID

from dishka import AsyncContainer, Scope

from hub.application.integrations.list_repositories.query import ListRepositoriesQuery
from hub.application.interfaces.facade import HubFacade as HubFacadeContract
from hub.application.interfaces.provider_execution import ExternalProviderOperation
from hub.application.shared.errors import CatalogForbidden, PlatformRequestError, ledger_unavailable
from hub.domain.errors import DomainError
from hub.infra.persistence.authorization_facts import AuthorizationFactsReader
from identity.contracts import (
    AuthenticatedPrincipal,
    IdentityAuthenticationRejected,
    IdentityServiceUnavailable,
)
from identity.contracts import IdentityFacade as IdentityFacadeContract
from shared.authorization.credentials import RequestCredentials, SessionCredentials
from shared.authorization.dispatch import require_authorized
from shared.authorization.interfaces import (
    AuthenticationRequired,
    AuthorizationDecisionPort,
    AuthorizationDenied,
    AuthorizationUnavailable,
)
from shared.authorization.models import AuthorizationRequest
from shared.db.unit_of_work import DatabaseUnavailable, SqlAlchemyUnitOfWork
from shared.mediator import Command, HandlerRegistry, Mediator, Query, UnsupportedCommandOrQuery
from shared.result import Result

ResultT = TypeVar("ResultT")
ActionResultT = TypeVar("ActionResultT")
_SYSTEM_SUBJECT = UUID(int=0)
_EXPECTED_ERRORS = (
    CatalogForbidden,
    PlatformRequestError,
    DomainError,
    AuthenticationRequired,
    AuthorizationDenied,
    AuthorizationUnavailable,
    IdentityServiceUnavailable,
)


class HubFacade(HubFacadeContract):
    def __init__(
        self,
        container: AsyncContainer,
        identity: IdentityFacadeContract,
        credentials: RequestCredentials,
        registry: HandlerRegistry,
    ) -> None:
        self._container = container
        self._identity = identity
        self._credentials = credentials
        self._registry = registry

    async def execute(self, command: Command[ResultT]) -> Result[ResultT]:
        return await self._execute(command)

    async def query(self, query: Query[ResultT]) -> Result[ResultT]:
        return await self._execute(query)

    async def execute_internal(self, command: Command[ResultT]) -> Result[ResultT]:
        """Trusted administrative entry point for bootstrap and host operations."""
        try:
            self._assert_registered(command)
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
                        CatalogForbidden(),
                    )
                    return await mediator.execute(command)

                return Result.ok(await self._run_uow(unit, run))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _execute(self, operation: Command[ResultT] | Query[ResultT]) -> Result[ResultT]:
        try:
            self._assert_registered(operation)
            if getattr(type(operation), "authorization_mode", "protected") != "protected":
                raise AuthorizationDenied()
            credentials = self._credentials.identity
            if not isinstance(credentials, SessionCredentials):
                raise AuthenticationRequired()
            if credentials.session_token is None:
                raise AuthenticationRequired()
            session_token = credentials.session_token
            identity_result = await self._identity.authenticate(
                session_token,
                csrf_token=credentials.csrf_token,
                csrf_required=credentials.csrf_required,
                lock_session=credentials.lock_session,
            )
            if identity_result.is_fail:
                identity_error = identity_result.failure.error
                if isinstance(identity_error, IdentityAuthenticationRejected):
                    raise AuthenticationRequired() from identity_error
                if isinstance(identity_error, IdentityServiceUnavailable):
                    raise identity_error
                raise AuthenticationRequired() from identity_error
            principal = identity_result.value
            handler_type = (
                self._registry.commands.get(type(operation))
                if isinstance(operation, Command)
                else self._registry.queries.get(type(operation))
            )
            if handler_type is None:
                raise UnsupportedCommandOrQuery("Unsupported command or query")
            if getattr(handler_type, "external_provider_operation", False):
                return await self._execute_provider_operation(
                    operation,
                    handler_type,
                    principal,
                    credentials,
                    session_token,
                )
            async with self._container(
                context={AuthenticatedPrincipal: principal}, scope=Scope.ACTION
            ) as action:
                facts_reader = await action.get(AuthorizationFactsReader)
                authorizer = await action.get(AuthorizationDecisionPort)
                unit = await action.get(SqlAlchemyUnitOfWork)
                mediator = Mediator(self._registry, action.get)

                async def run() -> ResultT:
                    authorized_operation = await self._authorized_operation(
                        facts_reader, authorizer, operation, principal.user_id
                    )
                    result = await mediator.dispatch(authorized_operation)
                    if credentials.csrf_required:
                        revalidated = await self._identity.authenticate(
                            session_token,
                            csrf_required=False,
                            lock_session=credentials.lock_session,
                        )
                        if revalidated.is_fail:
                            error = revalidated.failure.error
                            if isinstance(error, IdentityServiceUnavailable):
                                raise error
                            raise AuthenticationRequired() from error
                    return result

                try:
                    return Result.ok(await unit.run(run))
                except DatabaseUnavailable as error:
                    raise ledger_unavailable() from error
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _execute_provider_operation(
        self,
        operation: Command[ResultT] | Query[ResultT],
        handler_type: type[Any],
        principal: AuthenticatedPrincipal,
        credentials: SessionCredentials,
        session_token: str,
    ) -> Result[ResultT]:
        actor_id = principal.user_id
        async with self._container(
            context={AuthenticatedPrincipal: principal}, scope=Scope.ACTION
        ) as action:
            facts_reader = await action.get(AuthorizationFactsReader)
            authorizer = await action.get(AuthorizationDecisionPort)
            unit = await action.get(SqlAlchemyUnitOfWork)
            handler = cast(ExternalProviderOperation[Any, Any, Any], await action.get(handler_type))

            async def prepare() -> tuple[Command[ResultT] | Query[ResultT], Any]:
                authorized = await self._authorized_operation(
                    facts_reader, authorizer, operation, actor_id
                )
                return authorized, await handler.prepare_external(authorized)

            try:
                authorized_operation, prepared = await unit.run(prepare)
            except DatabaseUnavailable as error:
                raise ledger_unavailable() from error

        if credentials.csrf_required:
            revalidated = await self._identity.authenticate(
                session_token,
                csrf_required=False,
                lock_session=credentials.lock_session,
            )
            if revalidated.is_fail:
                identity_error = revalidated.failure.error
                if isinstance(identity_error, IdentityServiceUnavailable):
                    raise identity_error
                raise AuthenticationRequired() from identity_error
        provider_result = await handler.execute_external(authorized_operation, prepared)
        if not getattr(handler_type, "persists_provider_result", False):
            return Result.ok(cast(ResultT, provider_result))

        revalidated = await self._identity.authenticate(
            session_token,
            csrf_required=False,
            lock_session=credentials.lock_session,
        )
        if revalidated.is_fail:
            identity_error = revalidated.failure.error
            if isinstance(identity_error, IdentityServiceUnavailable):
                raise identity_error
            raise AuthenticationRequired() from identity_error

        async with self._container(
            context={AuthenticatedPrincipal: principal}, scope=Scope.ACTION
        ) as action:
            facts_reader = await action.get(AuthorizationFactsReader)
            authorizer = await action.get(AuthorizationDecisionPort)
            unit = await action.get(SqlAlchemyUnitOfWork)
            persistence_handler = await action.get(handler_type)

            async def persist() -> ResultT:
                authorized = await self._authorized_operation(
                    facts_reader, authorizer, operation, actor_id
                )
                persist_result = persistence_handler.persist_external
                return cast(ResultT, await persist_result(authorized, provider_result))

            try:
                return Result.ok(await unit.run(persist))
            except DatabaseUnavailable as error:
                raise ledger_unavailable() from error

    async def _authorized_operation(
        self,
        facts_reader: AuthorizationFactsReader,
        authorizer: AuthorizationDecisionPort,
        operation: Command[ResultT] | Query[ResultT],
        actor_id: UUID,
    ) -> Command[ResultT] | Query[ResultT]:
        facts = await facts_reader.read(subject_id=actor_id, operation=operation)
        decision = await require_authorized(
            authorizer,
            operation,
            facts,
            lambda reason: self._denied(reason),
        )
        if isinstance(operation, ListRepositoriesQuery):
            if decision.visibility is None:
                raise AuthorizationDenied()
            return cast(
                Command[ResultT] | Query[ResultT],
                ListRepositoriesQuery(
                    project_id=operation.project_id,
                    visibility=decision.visibility,
                ),
            )
        return operation

    @staticmethod
    def _denied(reason: str | None) -> Exception:
        if reason == "not_found":
            return PlatformRequestError("not_found", "Resource or project not found", 404)
        return CatalogForbidden()

    def _assert_registered(self, operation: object) -> None:
        if isinstance(operation, Command):
            registered = type(operation) in self._registry.commands
        elif isinstance(operation, Query):
            registered = type(operation) in self._registry.queries
        else:
            raise UnsupportedCommandOrQuery("Unsupported command or query")
        if not registered:
            raise UnsupportedCommandOrQuery("Unsupported command or query")

    @staticmethod
    async def _run_uow(
        unit: SqlAlchemyUnitOfWork, action: Callable[[], Awaitable[ActionResultT]]
    ) -> ActionResultT:
        try:
            return await unit.run(action)
        except DatabaseUnavailable as error:
            raise ledger_unavailable() from error
