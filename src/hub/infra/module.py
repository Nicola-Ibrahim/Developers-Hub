"""Hub Module: resolve trusted facts, ask OPA, then dispatch inside one action UoW."""

from dataclasses import replace
from typing import TypeVar, cast
from uuid import UUID

from dishka import AsyncContainer, Scope
from pydantic import BaseModel
from sqlalchemy import select

from hub.application.interfaces.module import PlatformModule as PlatformModuleContract
from hub.application.projects.bootstrap_project_admin.command import BootstrapProjectAdmin
from hub.application.projects.create_project.command import CreateProject
from hub.application.projects.list_projects.query import ListProjects
from hub.application.shared.errors import (
    CatalogForbidden,
    PlatformRequestError,
    ledger_unavailable,
    resource_not_found,
)
from hub.authorization import authorization_facts
from hub.domain.errors import DomainError
from hub.infra.handlers import PLATFORM_HANDLER_REGISTRY
from hub.infra.persistence.authorization import target_project_id, trusted_ownership_facts
from hub.infra.persistence.models.integrations import ConnectedRepositoryRow, RepositoryAccessRow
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
from shared.mediator import Command, Mediator, Query, UnsupportedMessage
from shared.result import Result

ResultT = TypeVar("ResultT")
_EXPECTED_ERRORS = (
    CatalogForbidden,
    PlatformRequestError,
    DomainError,
    AuthorizationDenied,
    AuthorizationUnavailable,
    AuthenticationRequired,
)
_SYSTEM_SUBJECT = UUID(int=0)


class PlatformModule(PlatformModuleContract):
    def __init__(self, container: AsyncContainer, authorizer: AuthorizationDecisionPort) -> None:
        self._container = container
        self._authorizer = authorizer

    async def execute(self, command: Command[ResultT]) -> Result[ResultT]:
        try:
            return Result.ok(await self._run(command, is_command=True))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def query(self, query: Query[ResultT]) -> Result[ResultT]:
        try:
            return Result.ok(await self._run(query, is_command=False))
        except _EXPECTED_ERRORS as error:
            return Result.fail(error)

    async def _run(
        self, message: Command[ResultT] | Query[ResultT], *, is_command: bool
    ) -> ResultT:
        registry = (
            PLATFORM_HANDLER_REGISTRY.commands if is_command else PLATFORM_HANDLER_REGISTRY.queries
        )
        if type(message) not in registry:
            raise UnsupportedMessage("Unsupported command" if is_command else "Unsupported query")
        if not isinstance(message, BaseModel):
            raise TypeError("Hub messages must be validated models")

        if isinstance(message, CreateProject | BootstrapProjectAdmin):
            facts = AuthorizationRequest(
                _SYSTEM_SUBJECT, message.authorization_action, "projects", role="system"
            )
            await require_authorized(self._authorizer, message, facts, CatalogForbidden())
            async with self._container(scope=Scope.ACTION) as container:
                unit = await container.get(SqlAlchemyUnitOfWork)
                try:
                    return await unit.run(
                        lambda: self._dispatch(message, is_command, container),
                        lambda result: result,
                    )
                except DatabaseUnavailable as error:
                    raise ledger_unavailable() from error
        credentials = await self._container.get(RequestCredentials)
        authenticator = await self._container.get(RequestAuthenticator)
        principal: TrustedIdentity = await authenticator.authenticate(credentials)
        actor_id, principal_project, principal_role, scopes = (
            principal.actor_id,
            principal.project_id,
            principal.role,
            principal.scopes,
        )
        if isinstance(message, ListProjects):
            message = message.model_copy(update={"actor_id": actor_id})
        else:
            project_id = getattr(message, "project_id", None)
            if project_id is None:
                project_id = principal_project
            async with self._container(scope=Scope.ACTION) as container:
                unit = await container.get(SqlAlchemyUnitOfWork)

                async def authorize_dispatch() -> ResultT:
                    resolved_project = project_id
                    if resolved_project is None:
                        resolved_project = await target_project_id(unit.session, message)
                    if resolved_project is None:
                        raise resource_not_found()
                    roles = await project_roles_for_operation(
                        unit.session,
                        actor_id,
                        (resolved_project,),
                        membership_target_id=getattr(message, "user_id", None),
                    )
                    role = roles.get(resolved_project)
                    if role is None:
                        if project_id is None:
                            raise resource_not_found()
                        raise CatalogForbidden()
                    if principal_project is not None and principal_project != resolved_project:
                        raise resource_not_found()
                    current = message.model_copy(
                        update={"actor_id": actor_id, "project_id": resolved_project}
                    )
                    facts = authorization_facts(
                        current,
                        actor_id=actor_id,
                        project_id=resolved_project,
                        role=role,
                        scopes=scopes,
                    )
                    facts = await trusted_ownership_facts(
                        unit.session, current, resolved_project, facts
                    )
                    repository_id = getattr(current, "repository_id", None)
                    if facts.resource_kind == "delivery" and isinstance(repository_id, UUID):
                        repository_role = await unit.session.scalar(
                            select(RepositoryAccessRow.role)
                            .join(
                                ConnectedRepositoryRow,
                                ConnectedRepositoryRow.id == RepositoryAccessRow.repository_id,
                            )
                            .where(
                                RepositoryAccessRow.repository_id == repository_id,
                                RepositoryAccessRow.user_id == actor_id,
                                ConnectedRepositoryRow.project_id == resolved_project,
                            )
                        )
                        facts = replace(facts, repository_role=repository_role)

                    def denied(reason: str | None) -> Exception:
                        if reason == "not_found":
                            return resource_not_found()
                        if reason == "ownership":
                            return PlatformRequestError(
                                "forbidden", "This action is not permitted", 403
                            )
                        return CatalogForbidden()

                    await require_authorized(self._authorizer, current, facts, denied)
                    return await self._dispatch(current, is_command, container)

                try:
                    return await unit.run(authorize_dispatch, lambda result: result)
                except DatabaseUnavailable as error:
                    raise ledger_unavailable() from error

        async with self._container(scope=Scope.ACTION) as container:
            unit = await container.get(SqlAlchemyUnitOfWork)

            async def authorize_projects() -> ResultT:
                facts = authorization_facts(
                    message, actor_id=actor_id, project_id=None, role=principal_role, scopes=scopes
                )
                await require_authorized(self._authorizer, message, facts, CatalogForbidden())
                return await self._dispatch(message, is_command, container)

            try:
                return await unit.run(authorize_projects, lambda result: result)
            except DatabaseUnavailable as error:
                raise ledger_unavailable() from error

    async def _dispatch(
        self,
        message: Command[ResultT] | Query[ResultT],
        is_command: bool,
        container: AsyncContainer | None = None,
    ) -> ResultT:
        source = container or self._container
        mediator = Mediator(
            PLATFORM_HANDLER_REGISTRY, lambda handler_type: source.get(handler_type)
        )
        if is_command:
            return cast(ResultT, await mediator.execute(cast(Command[ResultT], message)))
        return cast(ResultT, await mediator.query(cast(Query[ResultT], message)))
