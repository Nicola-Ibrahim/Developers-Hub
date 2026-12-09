"""Immutable command and query handler mappings built by the inspector."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from shared.mediator.errors import RegistrationError
from shared.mediator.messages import Command, Query


@dataclass(frozen=True, slots=True, init=False)
class HandlerRegistry:
    """Map each command and query type to exactly one handler type."""

    commands: Mapping[type[Command[Any]], type[Any]]
    queries: Mapping[type[Query[Any]], type[Any]]

    def __init__(
        self,
        *,
        commands: Iterable[tuple[type[Command[Any]], type[Any]]],
        queries: Iterable[tuple[type[Query[Any]], type[Any]]],
    ) -> None:
        object.__setattr__(self, "commands", MappingProxyType(self._build(commands, Command)))
        object.__setattr__(self, "queries", MappingProxyType(self._build(queries, Query)))

    def require_messages_registered(
        self, messages: Iterable[type[Command[Any]] | type[Query[Any]]]
    ) -> None:
        for command_or_query in messages:
            registered = self.commands if issubclass(command_or_query, Command) else self.queries
            if command_or_query not in registered:
                raise RegistrationError(
                    "No handler for required command or query "
                    f"{command_or_query.__module__}.{command_or_query.__qualname__}"
                )

    @staticmethod
    def _build(
        registrations: Iterable[tuple[type[Any], type[Any]]], marker: type[Any]
    ) -> dict[type[Any], type[Any]]:
        result: dict[type[Any], type[Any]] = {}
        for command_or_query, handler in registrations:
            if not isinstance(command_or_query, type) or not issubclass(command_or_query, marker):
                raise RegistrationError("A command or query is registered under the wrong kind")
            if command_or_query in result:
                raise RegistrationError(
                    f"{command_or_query.__qualname__} has more than one handler"
                )
            if not isinstance(handler, type) or not callable(getattr(handler, "execute", None)):
                raise RegistrationError("A registered handler must define execute")
            result[command_or_query] = handler
        return result
