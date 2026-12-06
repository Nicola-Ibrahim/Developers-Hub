"""Typed commands and queries dispatched by the shared mediator."""

from typing import Any, TypeVar

ResultT = TypeVar("ResultT")


class Command[ResultT]:
    """A state-changing request with a statically known result type."""


class Query[ResultT]:
    """A read request with a statically known result type."""


class CommandHandler[CommandT: Command[Any]]:
    """Handler contract for one command type.

    Concrete handlers implement ``execute(command)`` or ``execute(query)``. The request type is
    declared in the base so the inspector can discover the binding at startup.
    """


class QueryHandler[QueryT: Query[Any]]:
    """Handler contract for one query type."""
