"""Public application message and dispatch types."""

from shared.mediator.errors import RegistrationError, UnsupportedMessage
from shared.mediator.inspector import HandlerInspector
from shared.mediator.mediator import Mediator
from shared.mediator.messages import Command, CommandHandler, Query, QueryHandler
from shared.mediator.registry import HandlerRegistry

__all__ = [
    "Command",
    "CommandHandler",
    "HandlerInspector",
    "HandlerRegistry",
    "Mediator",
    "Query",
    "QueryHandler",
    "RegistrationError",
    "UnsupportedMessage",
]
