"""Discover and validate decorated CQRS handlers at composition time."""

import inspect
from importlib import import_module
from pkgutil import walk_packages
from types import ModuleType
from typing import Any, get_type_hints

from shared.mediator.decorators import HANDLER_METADATA, HandlerMetadata
from shared.mediator.errors import RegistrationError
from shared.mediator.messages import AuthorizationMetadata, Command, Query
from shared.mediator.registry import HandlerRegistry


class HandlerDiscovery:
    """Build an immutable registry from one bounded context's application package."""

    @classmethod
    def discover(cls, application: ModuleType) -> HandlerRegistry:
        commands: list[tuple[type[Command[Any]], type[Any]]] = []
        queries: list[tuple[type[Query[Any]], type[Any]]] = []
        external_operations: list[
            tuple[type[Command[Any]] | type[Query[Any]], type[Any], bool]
        ] = []
        messages: set[type[Command[Any]] | type[Query[Any]]] = set()

        for entry in walk_packages(application.__path__, application.__name__ + "."):
            module = import_module(entry.name)
            for value in vars(module).values():
                if not isinstance(value, type) or value.__module__ != entry.name:
                    continue
                if value not in (Command, Query) and issubclass(value, Command | Query):
                    messages.add(value)
                metadata = vars(value).get(HANDLER_METADATA)
                if metadata is None:
                    continue
                if not isinstance(metadata, HandlerMetadata):
                    raise RegistrationError(f"{value.__qualname__} has invalid handler metadata")
                cls._validate_declaration(value, metadata)
                if metadata.kind == "command":
                    commands.append((metadata.message_type, value))  # type: ignore[arg-type]
                elif metadata.kind == "query":
                    queries.append((metadata.message_type, value))  # type: ignore[arg-type]
                else:
                    raise RegistrationError(f"{value.__qualname__} has an invalid handler kind")
                if metadata.external:
                    external_operations.append(
                        (metadata.message_type, value, metadata.persists_result)  # type: ignore[arg-type]
                    )

        registry = HandlerRegistry(
            commands=commands,
            queries=queries,
            external_operations=external_operations,
        )
        for message in messages:
            authorization = getattr(message, "authorization", None)
            if not isinstance(authorization, AuthorizationMetadata):
                raise RegistrationError(
                    f"{message.__qualname__} must declare typed authorization metadata"
                )
            mode = authorization.mode
            if mode not in {"protected", "public", "internal"}:
                raise RegistrationError(
                    f"{message.__qualname__} must declare a valid authorization mode"
                )
            action = authorization.action
            if mode in {"protected", "internal"} and (
                not isinstance(action, str) or not action.strip()
            ):
                raise RegistrationError(
                    f"{message.__qualname__} must declare an authorization action"
                )
        registry.require_messages_registered(messages)
        return registry

    @classmethod
    def _validate_declaration(cls, handler: type[Any], metadata: HandlerMetadata) -> None:
        message_type = metadata.message_type
        expected_base = Command if metadata.kind == "command" else Query
        if (
            not isinstance(message_type, type)
            or not issubclass(message_type, expected_base)
            or message_type in (Command, Query)
        ):
            raise RegistrationError(f"{handler.__qualname__} declares an invalid message type")

        execute = getattr(handler, "execute", None)
        if metadata.external:
            prepare = getattr(handler, "prepare_external", None)
            if not callable(prepare):
                raise RegistrationError(f"{handler.__qualname__} must declare prepare_external")
            cls._validate_handler_message_parameter(
                handler, "prepare_external", prepare, message_type
            )
            persist = getattr(handler, "persist_external", None)
            if metadata.persists_result:
                if not callable(persist):
                    raise RegistrationError(f"{handler.__qualname__} must declare persist_external")
                cls._validate_handler_message_parameter(
                    handler,
                    "persist_external",
                    persist,
                    message_type,
                    parameter_count=3,
                )
            elif callable(persist):
                raise RegistrationError(
                    f"{handler.__qualname__} declares persistence without registration metadata"
                )
            if callable(execute):
                raise RegistrationError(
                    f"{handler.__qualname__} must not orchestrate an external operation in execute"
                )
            return
        if not callable(execute):
            raise RegistrationError(f"{handler.__qualname__} must declare execute")
        cls._validate_handler_message_parameter(handler, "execute", execute, message_type)

    @staticmethod
    def _validate_handler_message_parameter(
        handler: type[Any],
        method_name: str,
        method: Any,
        message_type: type[Any],
        *,
        parameter_count: int = 2,
    ) -> None:
        parameters = tuple(inspect.signature(method).parameters.values())
        if len(parameters) != parameter_count:
            raise RegistrationError(
                f"{handler.__qualname__}.{method_name} must accept self and one message"
            )
        try:
            message_parameter = get_type_hints(method).get(parameters[1].name)
        except (NameError, TypeError) as error:
            raise RegistrationError(
                f"{handler.__qualname__}.{method_name} has unresolved type annotations"
            ) from error
        if message_parameter is not message_type:
            raise RegistrationError(
                f"{handler.__qualname__}.{method_name} must accept {message_type.__qualname__}"
            )
