"""Hub Module: resolve trusted facts, ask OPA, then dispatch inside one action UoW."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import TypeVar, cast
from uuid import UUID

from dishka import AsyncContainer, Scope
from pydantic import BaseModel

from hub.application.interfaces.facade import HubFacade as HubFacadeContract
from hub.application.projects.bootstrap_project_admin.command import BootstrapProjectAdminCommand
from hub.application.projects.create_project.command import CreateProjectCommand
from hub.application.projects.list_projects.query import ListProjectsQuery
from hub.application.projects.result import ProjectDetails
from hub.application.shared.errors import (
    CatalogForbidden,
    PlatformRequestError,
    ledger_unavailable,
    resource_not_found,
)
from hub.authorization import authorization_facts
from hub.domain.errors import DomainError
from hub.infra.persistence.authorization import (
    repository_role_for_operation,
    target_project_id,
    trusted_ownership_facts,
)
from hub.infra.persistence.resource_request_authority import project_roles_for_operation
from shared.authorization.credentials import RequestCredentials
from shared.authorization.dispatch import require_authorized
from shared.authorization.interfaces import (
    AuthenticationRequired,
    AuthorizationDecisionPort,
    AuthorizationDenied,
    AuthorizationUnavailable,
    RequestAuthenticator,
)
from shared.authorization.models import AuthorizationRequest, TrustedIdentity
from shared.db.unit_of_work import DatabaseUnavailable, SqlAlchemyUnitOfWork
from shared.mediator import Command, HandlerRegistry, Mediator, Query, UnsupportedCommandOrQuery
from shared.result import Result

ResultT = TypeVar("ResultT")
ActionResultT = TypeVar("ActionResultT")
_EXPECTED_ERRORS = (
    CatalogForbidden,
    PlatformRequestError,
    DomainError,
    AuthorizationDenied,
    AuthorizationUnavailable,
    AuthenticationRequired,
)
_SYSTEM_SUBJECT = UUID(int=0)


class HubFacade(HubFacadeContract):
    def __init__(
        self,
        container: AsyncContainer,
        authorizer: AuthorizationDecisionPort,
        registry: HandlerRegistry,
    ) -> None:
        self._container = container
        self._authorizer = authorizer
        self._registry = registry

    async def execute(self, command: Command[ResultT]) -> Result[ResultT]:
        try:
            return Result.ok(await self._run(command))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def query(self, query: Query[ResultT]) -> Result[ResultT]:
        try:
            return Result.ok(await self._run(query))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _run(self, command_or_query: Command[ResultT] | Query[ResultT]) -> ResultT:
        if isinstance(command_or_query, Command):
            kind = "command"
            registered = type(command_or_query) in self._registry.commands
        elif isinstance(command_or_query, Query):
            kind = "query"
            registered = type(command_or_query) in self._registry.queries
        else:
            raise UnsupportedCommandOrQuery("Unsupported command or query")
        if not registered:
            raise UnsupportedCommandOrQuery(f"Unsupported {kind}")
        if not isinstance(command_or_query, BaseModel):
            raise TypeError("Hub commands and queries must be validated models")

        if isinstance(command_or_query, CreateProjectCommand | BootstrapProjectAdminCommand):
            facts = AuthorizationRequest(
                _SYSTEM_SUBJECT, command_or_query.authorization_action, "projects", role="system"
            )
            await require_authorized(self._authorizer, command_or_query, facts, CatalogForbidden())
            return await self._run_action(
                lambda container, _unit: self._dispatch(command_or_query, container)
            )

        credentials = await self._container.get(RequestCredentials)
        authenticator = await self._container.get(RequestAuthenticator)
        principal: TrustedIdentity = await authenticator.authenticate(credentials)
        actor_id, principal_project, principal_role, scopes = (
            principal.actor_id,
            principal.project_id,
            principal.role,
            principal.scopes,
        )
        if isinstance(command_or_query, ListProjectsQuery):
            command_or_query = command_or_query.model_copy(update={"actor_id": actor_id})
            return cast(
                ResultT,
                await self._run_action(
                    lambda container, unit: self._authorize_project_list(
                        command_or_query, actor_id, principal_role, scopes, container, unit
                    )
                ),
            )

        project_id = getattr(command_or_query, "project_id", None) or principal_project

        async def authorize_target(
            container: AsyncContainer, unit: SqlAlchemyUnitOfWork
        ) -> ResultT:
            resolved_project = project_id
            if resolved_project is None:
                resolved_project = await target_project_id(unit.session, command_or_query)
            if resolved_project is None:
                raise resource_not_found()
            roles = await project_roles_for_operation(
                unit.session,
                actor_id,
                (resolved_project,),
                membership_target_id=getattr(command_or_query, "user_id", None),
            )
            role = roles.get(resolved_project)
            if role is None:
                if project_id is None:
                    raise resource_not_found()
                raise CatalogForbidden()
            if principal_project is not None and principal_project != resolved_project:
                raise resource_not_found()
            authorized_message = command_or_query.model_copy(
                update={"actor_id": actor_id, "project_id": resolved_project}
            )
            facts = authorization_facts(
                authorized_message,
                actor_id=actor_id,
                project_id=resolved_project,
                role=role,
                scopes=scopes,
            )
            facts = await trusted_ownership_facts(
                unit.session, authorized_message, resolved_project, facts
            )
            repository_id = getattr(authorized_message, "repository_id", None)
            if facts.resource_kind in {"delivery", "integrations"} and isinstance(
                repository_id, UUID
            ):
                repository_exists, repository_role = await repository_role_for_operation(
                    unit.session,
                    project_id=resolved_project,
                    repository_id=repository_id,
                    user_id=actor_id,
                )
                facts = replace(
                    facts,
                    repository_role=repository_role,
                    target_exists=repository_exists,
                )

            def denied(reason: str | None) -> Exception:
                if reason == "not_found":
                    return resource_not_found()
                if reason == "ownership":
                    return PlatformRequestError("forbidden", "This action is not permitted", 403)
                return CatalogForbidden()

            await require_authorized(self._authorizer, authorized_message, facts, denied)
            return await self._dispatch(authorized_message, container)

        return await self._run_action(authorize_target)

    async def _authorize_project_list(
        self,
        query: ListProjectsQuery,
        actor_id: UUID,
        role: str | None,
        scopes: tuple[str, ...],
        container: AsyncContainer,
        _unit: SqlAlchemyUnitOfWork,
    ) -> tuple[ProjectDetails, ...]:
        facts = authorization_facts(
            query, actor_id=actor_id, project_id=None, role=role, scopes=scopes
        )
        await require_authorized(self._authorizer, query, facts, CatalogForbidden())
        mediator = Mediator(self._registry, container.get)
        return await mediator.query(query)

    async def _run_action(
        self,
        action: Callable[[AsyncContainer, SqlAlchemyUnitOfWork], Awaitable[ActionResultT]],
    ) -> ActionResultT:
        async with self._container(scope=Scope.ACTION) as container:
            unit = await container.get(SqlAlchemyUnitOfWork)
            try:
                return await unit.run(lambda: action(container, unit), lambda result: result)
            except DatabaseUnavailable as error:
                raise ledger_unavailable() from error

    async def _dispatch(
        self,
        command_or_query: Command[ResultT] | Query[ResultT],
        container: AsyncContainer,
    ) -> ResultT:
        mediator = Mediator(self._registry, container.get)
        return await mediator.dispatch(command_or_query)
