from typing import Literal
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter

from api.core.errors import APIError, error_responses
from api.core.schemas import Contract
from shared.application.interfaces.readiness import ReadinessProbe
from shared.authorization.interfaces import (
    AuthorizationDecisionPort,
    AuthorizationUnavailable,
)
from shared.authorization.models import AuthorizationRequest

router = APIRouter()


class LivenessResponse(Contract):
    status: Literal["alive"]


class ReadinessResponse(Contract):
    status: Literal["ready"]


@router.get("/health/live", tags=["health"], responses=error_responses(500))
def live() -> LivenessResponse:
    return LivenessResponse(status="alive")


@router.get("/health/ready", tags=["health"], responses=error_responses(503, 500))
@inject
async def ready(probe: FromDishka[ReadinessProbe]) -> ReadinessResponse:
    outcome = await probe.inspect()
    if outcome == "database_unavailable":
        raise APIError(503, "database_unavailable", "Database unavailable")
    if outcome != "ready":
        raise APIError(503, "schema_not_ready", "Run the required schema migrations")
    return ReadinessResponse(status="ready")


@router.get("/health/authorization", tags=["health"], responses=error_responses(503, 500))
@inject
async def authorization_ready(
    authorizer: FromDishka[AuthorizationDecisionPort],
) -> ReadinessResponse:
    try:
        decision = await authorizer.evaluate(
            AuthorizationRequest(UUID(int=0), "health.probe", "health")
        )
    except AuthorizationUnavailable:
        raise APIError(503, "authorization_unavailable", "Authorization unavailable") from None
    if decision.allowed or decision.policy_revision != "authorization-v1":
        raise APIError(503, "authorization_not_ready", "Authorization policy not ready")
    return ReadinessResponse(status="ready")
