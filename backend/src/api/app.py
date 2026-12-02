"""FastAPI application, error mapping, routing and configured app factory."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Lifespan

from api.core.errors import (
    APPLICATION_ERRORS,
    APIError,
    error_response,
    handle_api_error,
    handle_application_error,
    handle_validation_error,
)
from api.core.middlewares.request_boundary import request_boundary
from api.router import router as api_router
from api.settings.config import APISettings, get_api_settings
from backend import BackendRuntime
from shared.infra.settings import Settings


class DevOpsHubAPI(FastAPI):
    """Configured HTTP application, independent of concrete infrastructure wiring."""

    def __init__(
        self,
        settings: APISettings | None = None,
        *,
        lifespan: Lifespan[FastAPI] | None = None,
    ) -> None:
        settings = settings or get_api_settings()
        super().__init__(
            title=settings.title,
            version=settings.version,
            description=settings.description,
            openapi_url=settings.openapi_url,
            docs_url=settings.docs_url,
            redoc_url=settings.redoc_url,
            lifespan=lifespan,
        )
        app = self
        app.middleware("http")(request_boundary)
        if settings.trusted_hosts:
            app.add_middleware(
                TrustedHostMiddleware,
                allowed_hosts=list(settings.trusted_hosts),
            )
        if settings.cors_allowed_origins:
            app.add_middleware(
                CORSMiddleware,
                allow_origins=list(settings.cors_allowed_origins),
                allow_credentials=True,
                allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                allow_headers=[
                    "Authorization",
                    "Content-Type",
                    "Idempotency-Key",
                    "X-CSRF-Token",
                ],
            )
        app.add_exception_handler(APIError, handle_api_error)  # type: ignore[arg-type]
        app.add_exception_handler(RequestValidationError, handle_validation_error)  # type: ignore[arg-type]

        for error_type in APPLICATION_ERRORS:
            app.exception_handler(error_type)(handle_application_error)

        @app.exception_handler(HTTPException)
        async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
            return error_response(
                request, exc.status_code, "http_error", "Request could not be completed"
            )

        app.include_router(api_router)


def create_app(
    settings: Settings | None = None,
    *,
    engine: AsyncEngine | None = None,
    container: AsyncContainer | None = None,
    api_settings: APISettings | None = None,
) -> FastAPI:
    """Build the HTTP app and its process composition; injected resources stay caller-owned."""
    runtime = BackendRuntime(
        settings,
        engine=engine,
        container=container,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        try:
            await runtime.start()
            yield
        finally:
            await runtime.close()

    app = DevOpsHubAPI(api_settings, lifespan=lifespan)
    setup_dishka(runtime.container, app)
    return app
