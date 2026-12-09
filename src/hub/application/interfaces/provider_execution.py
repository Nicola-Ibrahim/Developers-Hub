"""Application boundary for external calls that must outlive a DB transaction."""

from typing import Protocol, TypeVar

OperationT = TypeVar("OperationT", contravariant=True)
PreparedT = TypeVar("PreparedT")
ResultT = TypeVar("ResultT", covariant=True)


class ExternalProviderOperation(Protocol[OperationT, PreparedT, ResultT]):
    """Split trusted local preparation from provider I/O outside the ACTION session."""

    async def prepare_external(self, operation: OperationT) -> PreparedT: ...

    async def execute_external(self, operation: OperationT, prepared: PreparedT) -> ResultT: ...
