"""Scope-local command and query handler resolution."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol, cast

from shared.mediator.errors import ExternalOperationRequiresFacade, UnsupportedCommandOrQuery
from shared.mediator.messages import Command, Query
from shared.mediator.registry import HandlerRegistry


class _Handler[ResponseT](Protocol):
    async def execute(
        self, command_or_query: Command[ResponseT] | Query[ResponseT]
    ) -> ResponseT: ...


class Mediator:
    """Resolve only the selected handler from the active dependency scope."""

    def __init__(
        self,
        registry: HandlerRegistry,
        resolve: Callable[[type[Any]], Awaitable[Any]],
    ) -> None:
        self._registry = registry
        self._resolve = resolve

    async def execute[ResponseT](self, command: Command[ResponseT]) -> ResponseT:
        if not isinstance(command, Command):
            raise UnsupportedCommandOrQuery("Unsupported command")
        return await self.dispatch(command)

    async def query[ResponseT](self, query: Query[ResponseT]) -> ResponseT:
        if not isinstance(query, Query):
            raise UnsupportedCommandOrQuery("Unsupported query")
        return await self.dispatch(query)

    async def dispatch[ResponseT](
        self, command_or_query: Command[ResponseT] | Query[ResponseT]
    ) -> ResponseT:
        if type(command_or_query) in self._registry.external_operations:
            raise ExternalOperationRequiresFacade(
                "Provider operations must be dispatched by the bounded-context facade"
            )
        if isinstance(command_or_query, Command):
            kind = "command"
            handler_type = self._registry.commands.get(type(command_or_query))
        elif isinstance(command_or_query, Query):
            kind = "query"
            handler_type = self._registry.queries.get(type(command_or_query))
        else:
            raise UnsupportedCommandOrQuery("Unsupported command or query")
        if handler_type is None:
            raise UnsupportedCommandOrQuery(f"Unsupported {kind}")
        # The registry stores runtime classes, so the registered pairing supplies the type.
        handler = cast(_Handler[ResponseT], await self._resolve(handler_type))
        return await handler.execute(command_or_query)
