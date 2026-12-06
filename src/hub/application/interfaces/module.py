"""Typed platform command/query dispatch contract."""

from abc import ABC, abstractmethod
from typing import TypeVar

from shared.mediator import Command, Query
from shared.result import Result

ResultT = TypeVar("ResultT")


class PlatformModule(ABC):
    @abstractmethod
    async def execute(self, command: Command[ResultT]) -> Result[ResultT]: ...

    @abstractmethod
    async def query(self, query: Query[ResultT]) -> Result[ResultT]: ...
