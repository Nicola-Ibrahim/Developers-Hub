"""Stable Identity values exposed to trusted host boundaries."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TypeVar
from uuid import UUID

from shared.mediator import Command, Query
from shared.result import Result

ResultT = TypeVar("ResultT")


class IdentityAuthenticationRejected(Exception):
    """The supplied browser session is invalid or no longer active."""

    code = "authentication_rejected"
    message = "Credentials or browser session are invalid"

    def __init__(self) -> None:
        super().__init__(self.message)


class IdentityServiceUnavailable(Exception):
    """Identity could not validate the browser session because its store is unavailable."""

    code = "database_unavailable"
    message = "Database unavailable"

    def __init__(self) -> None:
        super().__init__(self.message)


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    user_id: UUID
    session_id: UUID


class IdentityFacade(ABC):
    """Public cross-context contract for browser authentication and Identity use cases."""

    @abstractmethod
    async def authenticate(
        self,
        session_token: str,
        *,
        csrf_token: str | None = None,
        csrf_required: bool = False,
        lock_session: bool = False,
    ) -> Result[AuthenticatedPrincipal]: ...

    @abstractmethod
    async def recover_csrf(self) -> Result[str]: ...

    @abstractmethod
    async def execute(self, command: Command[ResultT]) -> Result[ResultT]: ...

    @abstractmethod
    async def query(self, query: Query[ResultT]) -> Result[ResultT]: ...
