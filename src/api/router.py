"""Top-level API routes grouped by health and bounded context."""

from fastapi import APIRouter, Depends

from api.core.security.request_identity import authenticated_identity
from api.health.metrics import router as metrics_router
from api.health.routes import router as health_router
from api.identity.authentication.routes import (
    router as authentication_router,
)
from api.identity.authentication.routes import (
    standalone_router as standalone_authentication_router,
)
from api.identity.principal.routes import standalone_router as principal_router
from api.identity.profile.routes import router as profile_router
from api.identity.sessions.routes import router as sessions_router
from api.identity.tokens.routes import router as tokens_router
from api.platform.catalog.routes import router as catalog_router
from api.platform.delivery.routes import router as delivery_router
from api.platform.integrations.routes import router as integrations_router
from api.platform.operations.routes import router as operations_router
from api.platform.projects.routes import router as projects_router
from api.platform.resources.routes import router as resources_router

router = APIRouter()
router.include_router(health_router)
router.include_router(metrics_router)
router.include_router(standalone_authentication_router, prefix="/api/v1")
router.include_router(principal_router, prefix="/api/v1")

identity_router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(authenticated_identity)],
)
identity_router.include_router(authentication_router)
identity_router.include_router(profile_router)
identity_router.include_router(sessions_router)
identity_router.include_router(tokens_router)
router.include_router(identity_router)

platform_router = APIRouter(prefix="/api/v1")
platform_router.include_router(projects_router)
platform_router.include_router(integrations_router)
platform_router.include_router(delivery_router)
platform_router.include_router(catalog_router)
platform_router.include_router(resources_router)
platform_router.include_router(operations_router)
router.include_router(platform_router)
