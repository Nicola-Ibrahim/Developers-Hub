"""Discover typed handlers declared in an application package."""

from collections.abc import Collection
from importlib import import_module
from pkgutil import walk_packages
from types import ModuleType
from typing import Any, get_args, get_origin

from shared.mediator.errors import RegistrationError
from shared.mediator.messages import Command, CommandHandler, Query, QueryHandler
from shared.mediator.registry import HandlerRegistry


class HandlerInspector:
    """Build a handler registry from application handler base declarations."""

    @classmethod
    def inspect(
        cls,
        application: ModuleType,
        *,
        internal_commands_and_queries: Collection[type[object]] = (),
    ) -> HandlerRegistry:
        commands: list[tuple[type[Command[Any]], type[Any]]] = []
        queries: list[tuple[type[Query[Any]], type[Any]]] = []
        commands_and_queries: set[type[Command[Any]] | type[Query[Any]]] = set()

        for entry in walk_packages(application.__path__, application.__name__ + "."):
            module = import_module(entry.name)
            for value in vars(module).values():
                if not isinstance(value, type) or value.__module__ != entry.name:
                    continue
                if issubclass(value, Command | Query) and value not in (Command, Query):
                    commands_and_queries.add(value)
                if value in (CommandHandler, QueryHandler):
                    continue
                if issubclass(value, CommandHandler):
                    command_or_query = cls._command_or_query_type(value, CommandHandler)
                    if not issubclass(command_or_query, Command):
                        raise RegistrationError("A command handler must declare a Command type")
                    if command_or_query in internal_commands_and_queries:
                        continue
                    commands.append((command_or_query, value))
                elif issubclass(value, QueryHandler):
                    command_or_query = cls._command_or_query_type(value, QueryHandler)
                    if not issubclass(command_or_query, Query):
                        raise RegistrationError("A query handler must declare a Query type")
                    if command_or_query in internal_commands_and_queries:
                        continue
                    queries.append((command_or_query, value))

        registry = HandlerRegistry(commands=commands, queries=queries)
        registry.require_commands_and_queries(
            commands_and_queries - set(internal_commands_and_queries)
        )
        return registry

    @staticmethod
    def _command_or_query_type(handler: type[Any], contract: type[Any]) -> type[Any]:
        for base in getattr(handler, "__orig_bases__", ()):
            if get_origin(base) is contract:
                args = get_args(base)
                if args and isinstance(args[0], type):
                    return args[0]
        raise RegistrationError(
            f"{handler.__module__}.{handler.__qualname__} must directly declare "
            f"{contract.__name__}[Message]"
        )
