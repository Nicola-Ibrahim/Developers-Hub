"""Immutable command and query handler mappings built by the inspector."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from shared.mediator.errors import RegistrationError
from shared.mediator.messages import Command, Query


@dataclass(frozen=True, slots=True)
class ExternalOperationRegistration:
    handler_type: type[Any]
    persists_result: bool


@dataclass(frozen=True, slots=True, init=False)
class HandlerRegistry:
    """Map each command and query type to exactly one handler type."""

    commands: Mapping[type[Command[Any]], type[Any]]
    queries: Mapping[type[Query[Any]], type[Any]]
    external_operations: Mapping[
        type[Command[Any]] | type[Query[Any]], ExternalOperationRegistration
    ]

    def __init__(
        self,
        *,
        commands: Iterable[tuple[type[Command[Any]], type[Any]]],
        queries: Iterable[tuple[type[Query[Any]], type[Any]]],
        external_operations: Iterable[
            tuple[type[Command[Any]] | type[Query[Any]], type[Any], bool]
        ] = (),
    ) -> None:
        external = tuple(external_operations)
        external_types = frozenset(item[0] for item in external)
        object.__setattr__(
            self, "commands", MappingProxyType(self._build(commands, Command, external_types))
        )
        object.__setattr__(
            self, "queries", MappingProxyType(self._build(queries, Query, external_types))
        )
        registered_external: dict[
            type[Command[Any]] | type[Query[Any]], ExternalOperationRegistration
        ] = {}
        for message_type, handler_type, persists_result in external:
            if message_type in registered_external:
                raise RegistrationError(
                    f"{message_type.__qualname__} has multiple external handlers"
                )
            if issubclass(message_type, Command):
                normal_handler = self.commands.get(message_type)
            else:
                normal_handler = self.queries.get(message_type)
            if normal_handler is not handler_type:
                raise RegistrationError("External handler does not match CQRS registration")
            registered_external[message_type] = ExternalOperationRegistration(
                handler_type, persists_result
            )
        object.__setattr__(self, "external_operations", MappingProxyType(registered_external))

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
        registrations: Iterable[tuple[type[Any], type[Any]]],
        marker: type[Any],
        external_types: frozenset[type[Any]],
    ) -> dict[type[Any], type[Any]]:
        result: dict[type[Any], type[Any]] = {}
        for command_or_query, handler in registrations:
            if not isinstance(command_or_query, type) or not issubclass(command_or_query, marker):
                raise RegistrationError("A command or query is registered under the wrong kind")
            if command_or_query in result:
                raise RegistrationError(
                    f"{command_or_query.__qualname__} has more than one handler"
                )
            if not isinstance(handler, type) or (
                command_or_query not in external_types
                and not callable(getattr(handler, "execute", None))
            ):
                raise RegistrationError("A registered handler must define execute")
            result[command_or_query] = handler
        return result
