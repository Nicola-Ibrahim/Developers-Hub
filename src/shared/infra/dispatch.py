"""Use a message registry to register constructor-injected handlers with Dishka."""

from collections.abc import Callable, Collection, Mapping
from typing import Any

from dishka import Provider, Scope

from shared.mediator import HandlerRegistry, RegistrationError


def register_handlers(
    provider: Provider,
    registry: HandlerRegistry,
    *,
    scope: Scope,
    messages: Collection[type[object]] | None = None,
    exclude_messages: Collection[type[object]] = (),
    factories: Mapping[type[object], Callable[..., Any]] | None = None,
) -> None:
    handlers = dict.fromkeys(
        handler
        for message, handler in (*registry.commands.items(), *registry.queries.items())
        if (messages is None or message in messages) and message not in exclude_messages
    )
    factories = factories or {}
    if factories.keys() - handlers.keys():
        raise RegistrationError("A handler factory has no message registration")
    for handler in handlers:
        provider.provide(factories.get(handler, handler), provides=handler, scope=scope)
