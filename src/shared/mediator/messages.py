"""Typed commands and queries dispatched by the shared mediator."""

from typing import ClassVar, TypeVar

ResultT = TypeVar("ResultT")


class Command[ResultT]:
    """A state-changing request with a statically known result type."""

    authorization_mode: ClassVar[str] = "protected"


class Query[ResultT]:
    """A read request with a statically known result type."""

    authorization_mode: ClassVar[str] = "protected"
