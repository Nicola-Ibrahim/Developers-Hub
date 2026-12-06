"""Own Platform authorization, action transactions and handler dispatch."""

from dataclasses import replace
from typing import TypeVar, cast

from dishka import AsyncContainer, Scope
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from hub.application.interfaces.module import PlatformModule as PlatformModuleContract
from hub.application.projects.list_projects.query import ListProjects
from hub.application.shared.dto import AccessContext, BrowserTargetAccess
from hub.application.shared.errors import (
    CatalogForbidden,
    PlatformRequestError,
    ledger_unavailable,
    resource_not_found,
)
from hub.authorization import ALL_SCOPES, authorization_facts
from hub.domain.errors import DomainError
from hub.infra.handlers import PLATFORM_HANDLER_REGISTRY
from hub.infra.persistence.authorization import target_project_id, trusted_ownership_facts
from hub.infra.persistence.resource_request_authority import project_roles_for_operation
from shared.authorization.dispatch import require_authorized
from shared.authorization.interfaces import (
    AuthorizationDecisionPort,
    AuthorizationDenied,
    AuthorizationUnavailable,
)
from shared.authorization.models import AuthorizationRequest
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
)


class PlatformModule(PlatformModuleContract):
    """Authorize and dispatch Platform commands and queries."""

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
        if not isinstance(message, BaseModel) or not (
            hasattr(message, "access") or isinstance(message, ListProjects)
        ):
            raise TypeError("Platform message lacks access context")

        async with self._container(scope=Scope.ACTION) as action_container:
            unit = await action_container.get(SqlAlchemyUnitOfWork)
            mediator = self._mediator(action_container)

            async def authorized() -> ResultT:
                if isinstance(message, ListProjects):
                    current = await self._authorize_projects(message, unit.session)
                    return cast(ResultT, await mediator.query(current))

                access = getattr(message, "access", None)
                target_role = None
                if isinstance(access, BrowserTargetAccess):
                    project_id = await target_project_id(unit.session, message)
                    if project_id is None:
                        raise resource_not_found()
                    roles = await project_roles_for_operation(
                        unit.session, access.user_id, (project_id,)
                    )
                    role = roles.get(project_id)
                    if role is None:
                        raise resource_not_found()
                    target_role = role
                    access = AccessContext(access.user_id, project_id, role, frozenset(ALL_SCOPES))
                if not isinstance(access, AccessContext):
                    raise TypeError("Platform message lacks authenticated access")
                facts = authorization_facts(message, access)
                if facts.project_id != access.project_id:
                    raise resource_not_found()
                if target_role is None:
                    roles = await project_roles_for_operation(
                        unit.session,
                        access.user_id,
                        (access.project_id,),
                        membership_target_id=getattr(message, "user_id", None),
                    )
                    role = roles.get(access.project_id)
                else:
                    role = target_role
                if role is None:
                    raise CatalogForbidden()
                current_access = replace(access, role=role)
                current = cast(
                    Command[ResultT] | Query[ResultT],
                    message.model_copy(update={"access": current_access}),
                )
                facts = await trusted_ownership_facts(
                    unit.session, current, current_access, replace(facts, role=role)
                )

                def denied(reason: str | None) -> Exception:
                    if reason == "not_found":
                        return resource_not_found()
                    if reason == "ownership":
                        return PlatformRequestError(
                            "forbidden", "This action is not permitted", 403
                        )
                    return CatalogForbidden()

                await require_authorized(self._authorizer, current, facts, denied)
                if is_command:
                    return cast(ResultT, await mediator.execute(cast(Command[ResultT], current)))
                return cast(ResultT, await mediator.query(cast(Query[ResultT], current)))

            try:
                return await unit.run(authorized, lambda value: value)
            except DatabaseUnavailable as error:
                raise ledger_unavailable() from error

    async def _authorize_projects(
        self, message: ListProjects, session: AsyncSession
    ) -> ListProjects:
        if any(access.user_id != message.user_id for access in message.accesses):
            raise CatalogForbidden()
        requested = {access.project_id: access for access in message.accesses}
        roles = await project_roles_for_operation(session, message.user_id, tuple(requested))
        accesses = tuple(
            replace(access, role=roles[project_id])
            for project_id, access in requested.items()
            if project_id in roles
        )
        current = message.model_copy(update={"accesses": accesses})
        if not accesses:
            await require_authorized(
                self._authorizer,
                current,
                AuthorizationRequest(
                    subject_id=message.user_id, action="projects.list", resource_kind="projects"
                ),
                CatalogForbidden(),
            )
        for access in accesses:
            await require_authorized(
                self._authorizer,
                current,
                authorization_facts(current, access, project_id=access.project_id),
                CatalogForbidden(),
            )
        return current

    @staticmethod
    def _mediator(container: AsyncContainer) -> Mediator:
        return Mediator(PLATFORM_HANDLER_REGISTRY, lambda handler_type: container.get(handler_type))
