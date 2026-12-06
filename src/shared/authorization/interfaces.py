"""Application boundary for policy evaluation."""

from abc import ABC, abstractmethod
from typing import Protocol

from shared.authorization.credentials import RequestCredentials
from shared.authorization.models import AuthorizationDecision, AuthorizationRequest, TrustedIdentity


class AuthorizationDenied(Exception):
    def __init__(
        self, status: int = 403, code: str = "forbidden", message: str = "Permission denied"
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class AuthorizationUnavailable(Exception):
    """Policy decision could not be obtained or validated."""


class AuthenticationRequired(Exception):
    """Request credentials do not identify an active principal."""


class RequestAuthenticator(Protocol):
    async def authenticate(self, credentials: RequestCredentials) -> TrustedIdentity: ...


class AuthorizationDecisionPort(ABC):
    @abstractmethod
    async def evaluate(self, request: AuthorizationRequest) -> AuthorizationDecision: ...
