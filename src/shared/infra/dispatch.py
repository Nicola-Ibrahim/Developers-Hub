"""Register command and query handlers with Dishka."""

from collections.abc import Callable, Collection, Mapping
from typing import Any

from dishka import Provider, Scope

from shared.mediator import HandlerRegistry, RegistrationError


def register_handlers(
    provider: Provider,
    registry: HandlerRegistry,
    *,
    scope: Scope,
    commands_and_queries: Collection[type[object]] | None = None,
    exclude_commands_and_queries: Collection[type[object]] = (),
    factories: Mapping[type[object], Callable[..., Any]] | None = None,
) -> None:
    handlers = dict.fromkeys(
        handler
        for command_or_query, handler in (
            *registry.commands.items(),
            *registry.queries.items(),
        )
        if (commands_and_queries is None or command_or_query in commands_and_queries)
        and command_or_query not in exclude_commands_and_queries
    )
    factories = factories or {}
    if factories.keys() - handlers.keys():
        raise RegistrationError("A handler factory has no command or query registration")
    for handler in handlers:
        provider.provide(factories.get(handler, handler), provides=handler, scope=scope)
