"""Scope-local command and query handler resolution."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol, cast

from shared.mediator.errors import UnsupportedMessage
from shared.mediator.messages import Command, Query
from shared.mediator.registry import HandlerRegistry


class _Handler[ResponseT](Protocol):
    async def execute(self, message: Command[ResponseT] | Query[ResponseT]) -> ResponseT: ...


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
            raise UnsupportedMessage("Unsupported command")
        handler = await self.resolve(command)
        return await handler.execute(command)

    async def query[ResponseT](self, query: Query[ResponseT]) -> ResponseT:
        if not isinstance(query, Query):
            raise UnsupportedMessage("Unsupported query")
        handler = await self.resolve(query)
        return await handler.execute(query)

    async def resolve[ResponseT](
        self, message: Command[ResponseT] | Query[ResponseT]
    ) -> _Handler[ResponseT]:
        registered = (
            self._registry.commands if isinstance(message, Command) else self._registry.queries
        )
        handler_type = registered.get(type(message))
        if handler_type is None:
            kind = "command" if isinstance(message, Command) else "query"
            raise UnsupportedMessage(f"Unsupported {kind}")
        # The registry stores runtime classes, so the registered pairing supplies the type.
        return cast(_Handler[ResponseT], await self._resolve(handler_type))
