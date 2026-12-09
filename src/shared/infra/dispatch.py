"""Register command and query handlers with Dishka."""

from dishka import Provider

from shared.mediator import HandlerRegistry


def register_handlers(
    provider: Provider,
    registry: HandlerRegistry,
) -> None:
    handlers = dict.fromkeys(
        handler
        for command_or_query, handler in (
            *registry.commands.items(),
            *registry.queries.items(),
        )
    )
    for handler in handlers:
        provider.provide(handler, provides=handler)
