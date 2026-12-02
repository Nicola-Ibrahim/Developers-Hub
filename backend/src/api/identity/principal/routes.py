"""Current principal route for bearer API credentials."""

from typing import Annotated

from fastapi import APIRouter, Depends

from api.core.dependencies import current_principal
from api.core.errors import error_responses
from api.identity.principal.schemas import PrincipalView

standalone_router = APIRouter()


@standalone_router.get(
    "/me",
    response_model=PrincipalView,
    tags=["identity"],
    responses=error_responses(400, 401, 409, 503),
)
async def me(principal: Annotated[PrincipalView, Depends(current_principal)]) -> PrincipalView:
    return principal
