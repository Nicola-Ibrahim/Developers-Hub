"""Immutable command and query handler mappings built by the inspector."""

from collections.abc import Iterable
from types import MappingProxyType
from typing import Any

from shared.mediator.errors import RegistrationError
from shared.mediator.messages import Command, Query


class HandlerRegistry:
    """Map each application message type to exactly one handler type."""

    def __init__(
        self,
        *,
        commands: Iterable[tuple[type[Command[Any]], type[Any]]],
        queries: Iterable[tuple[type[Query[Any]], type[Any]]],
    ) -> None:
        self.commands = MappingProxyType(self._build(commands, Command))
        self.queries = MappingProxyType(self._build(queries, Query))

    def require_messages(self, messages: Iterable[type[Command[Any]] | type[Query[Any]]]) -> None:
        for message in messages:
            registered = self.commands if issubclass(message, Command) else self.queries
            if message not in registered:
                raise RegistrationError(
                    f"No handler for required message {message.__module__}.{message.__qualname__}"
                )

    @staticmethod
    def _build(
        registrations: Iterable[tuple[type[Any], type[Any]]], marker: type[Any]
    ) -> dict[type[Any], type[Any]]:
        result: dict[type[Any], type[Any]] = {}
        for message, handler in registrations:
            if not isinstance(message, type) or not issubclass(message, marker):
                raise RegistrationError("A message is registered under the wrong kind")
            if message in result:
                raise RegistrationError(f"{message.__qualname__} has more than one handler")
            if not isinstance(handler, type) or not callable(getattr(handler, "execute", None)):
                raise RegistrationError("A registered handler must define execute")
            result[message] = handler
        return result
