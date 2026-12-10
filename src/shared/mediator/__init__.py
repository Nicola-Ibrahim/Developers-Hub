"""Public command, query, and dispatch types."""

from shared.mediator.decorators import (
    command_handler,
    external_command_handler,
    external_query_handler,
    query_handler,
)
from shared.mediator.discovery import HandlerDiscovery
from shared.mediator.errors import (
    ExternalOperationRequiresFacade,
    RegistrationError,
    UnsupportedCommandOrQuery,
)
from shared.mediator.mediator import Mediator
from shared.mediator.messages import AuthorizationMetadata, Command, Query
from shared.mediator.registry import HandlerRegistry

__all__ = [
    "Command",
    "AuthorizationMetadata",
    "HandlerDiscovery",
    "HandlerRegistry",
    "ExternalOperationRequiresFacade",
    "Mediator",
    "Query",
    "RegistrationError",
    "UnsupportedCommandOrQuery",
    "command_handler",
    "external_command_handler",
    "external_query_handler",
    "query_handler",
]
