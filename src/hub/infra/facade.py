"""Hub request boundary: Identity authentication, OPA, ACTION transaction, Mediator."""

from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from dishka import AsyncContainer, Scope

from hub.application.interfaces.facade import HubFacade as HubFacadeContract
from hub.application.shared.errors import CatalogForbidden, PlatformRequestError, ledger_unavailable
from hub.domain.errors import DomainError
from hub.infra.persistence.authorization_facts import AuthorizationFactsReader
from identity.contracts import IdentityAuthenticationRejected, IdentityServiceUnavailable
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
                        AuthorizationRequest(_SYSTEM_SUBJECT, "", "system"),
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
            identity_result = await self._identity.authenticate(
                credentials.session_token,
                project_id=credentials.project_id,
                csrf_token=credentials.csrf_token,
                mutate=credentials.mutate,
            )
            if identity_result.is_fail:
                identity_error = identity_result.failure.error
                if isinstance(identity_error, IdentityAuthenticationRejected):
                    raise AuthenticationRequired() from identity_error
                if isinstance(identity_error, IdentityServiceUnavailable):
                    raise identity_error
                raise AuthenticationRequired() from identity_error
            principal = identity_result.value
            async with self._container(scope=Scope.ACTION) as action:
                facts_reader = await action.get(AuthorizationFactsReader)
                authorizer = await action.get(AuthorizationDecisionPort)
                unit = await action.get(SqlAlchemyUnitOfWork)
                mediator = Mediator(self._registry, action.get)

                async def run() -> ResultT:
                    facts = await facts_reader.read(
                        subject_id=principal.user_id, operation=operation
                    )
                    await require_authorized(
                        authorizer,
                        operation,
                        facts,
                        lambda reason: self._denied(reason),
                    )
                    updates = {"actor_id": principal.user_id}
                    if facts.project_id is not None and hasattr(operation, "project_id"):
                        updates["project_id"] = facts.project_id
                    authorized_operation = (
                        operation.model_copy(update=updates)
                        if hasattr(operation, "model_copy")
                        else operation
                    )
                    return await mediator.dispatch(authorized_operation)

                try:
                    return Result.ok(await unit.run(run, lambda result: result))
                except DatabaseUnavailable as error:
                    raise ledger_unavailable() from error
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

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

    async def _run_action(
        self, dispatch: Callable[[Mediator], Awaitable[ActionResultT]]
    ) -> ActionResultT:
        async with self._container(scope=Scope.ACTION) as action:
            unit = await action.get(SqlAlchemyUnitOfWork)
            mediator = Mediator(self._registry, action.get)
            try:
                return await unit.run(lambda: dispatch(mediator), lambda result: result)
            except DatabaseUnavailable as error:
                raise ledger_unavailable() from error

    @staticmethod
    async def _run_uow(
        unit: SqlAlchemyUnitOfWork, action: Callable[[], Awaitable[ActionResultT]]
    ) -> ActionResultT:
        try:
            return await unit.run(action, lambda result: result)
        except DatabaseUnavailable as error:
            raise ledger_unavailable() from error
