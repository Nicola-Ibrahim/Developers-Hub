"""Public command, query, and dispatch types."""

from shared.mediator.decorators import command_handler, query_handler
from shared.mediator.discovery import HandlerDiscovery
from shared.mediator.errors import RegistrationError, UnsupportedCommandOrQuery
from shared.mediator.mediator import Mediator
from shared.mediator.messages import Command, Query
from shared.mediator.registry import HandlerRegistry

__all__ = [
    "Command",
    "HandlerDiscovery",
    "HandlerRegistry",
    "Mediator",
    "Query",
    "RegistrationError",
    "UnsupportedCommandOrQuery",
    "command_handler",
    "query_handler",
]
