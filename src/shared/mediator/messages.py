"""Typed commands and queries dispatched by the shared mediator."""

from typing import TypeVar

ResultT = TypeVar("ResultT")


class Command[ResultT]:
    """A state-changing request with a statically known result type."""


class Query[ResultT]:
    """A read request with a statically known result type."""
