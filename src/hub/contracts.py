"""Stable public contracts exposed by the Hub bounded context."""

from abc import ABC, abstractmethod
from typing import TypeVar
from uuid import UUID

from shared.mediator import Command, Query
from shared.result import Result

ResultT = TypeVar("ResultT")


class HubFacade(ABC):
    @abstractmethod
    async def execute(self, command: Command[ResultT]) -> Result[ResultT]: ...

    @abstractmethod
    async def query(self, query: Query[ResultT]) -> Result[ResultT]: ...

    @abstractmethod
    async def execute_internal(self, command: Command[ResultT]) -> Result[ResultT]: ...


class HubAccountDeactivation(ABC):
    """Transaction-compatible Hub membership policy for Identity deactivation."""

    @abstractmethod
    async def allow_user_deactivation(self, user_id: UUID) -> bool: ...

    @abstractmethod
    async def demote_user_admin_memberships(self, user_id: UUID) -> None: ...
