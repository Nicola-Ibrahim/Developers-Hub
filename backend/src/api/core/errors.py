from typing import Any, Never

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api.core.schemas import ErrorResponse
from devops_platform.application.shared.errors import CatalogForbidden, PlatformRequestError
from devops_platform.domain import DomainError
from identity.application.shared.errors import IdentityUnavailable
from identity.domain.errors import AuthenticationRejected, IdentityValidationError
from shared.authorization.interfaces import AuthorizationDenied, AuthorizationUnavailable
from shared.result import Failure

APPLICATION_ERRORS = (
    AuthenticationRejected,
    PlatformRequestError,
    CatalogForbidden,
    IdentityUnavailable,
    AuthorizationDenied,
    AuthorizationUnavailable,
    IdentityValidationError,
    DomainError,
)


class APIError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=status,
        content={"code": code, "message": message, "request_id": request.state.request_id},
        headers=headers,
    )


async def handle_api_error(request: Request, exc: APIError) -> JSONResponse:
    return error_response(request, exc.status, exc.code, exc.message)


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Pydantic's default errors can echo input, including a submitted secret.
    return error_response(request, 422, "invalid_request", "Request validation failed")


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": ErrorResponse} for status in statuses}


def application_error(exc: Exception) -> APIError:
    match exc:
        case PlatformRequestError() | AuthorizationDenied():
            return APIError(exc.status, exc.code, exc.message)
        case AuthenticationRejected():
            return APIError(401, exc.code, exc.message)
        case CatalogForbidden():
            return APIError(403, exc.code, exc.message)
        case IdentityUnavailable():
            return APIError(503, exc.code, exc.message)
        case AuthorizationUnavailable():
            return APIError(
                503, "authorization_unavailable", "Authorization is temporarily unavailable"
            )
        case IdentityValidationError() | DomainError():
            return APIError(422, exc.code, exc.message)
        case _:
            raise exc


def raise_application_error(failure: Failure) -> Never:
    raise application_error(failure.error) from failure.error


async def handle_application_error(request: Request, exc: Exception) -> JSONResponse:
    return await handle_api_error(request, application_error(exc))
