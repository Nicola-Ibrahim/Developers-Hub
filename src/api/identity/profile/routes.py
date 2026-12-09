"""Browser-only self-service profile routes."""

from typing import Annotated

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Response

from api.core.dependencies import IdentityPrincipal
from api.core.errors import error_responses, raise_application_error
from api.identity.authentication.credentials import (
    CSRF_HEADER,
)
from api.identity.profile.schemas import (
    ProfileResponse,
    UpdateProfileRequest,
)
from identity.application.interfaces.facade import IdentityFacade
from identity.application.profile.read_profile.query import ProfileQuery
from identity.application.profile.update_profile.command import UpdateProfileCommand

router = APIRouter()


@router.get(
    "/me/profile",
    response_model=ProfileResponse,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 503),
)
@inject
async def get_profile(
    actor: IdentityPrincipal,
    response: Response,
    module: FromDishka[IdentityFacade],
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    query = ProfileQuery(actor_id=actor.user_id)
    result = await module.query(query)

    return result.on_match(
        lambda profile: ProfileResponse(
            user_id=profile.user_id, user_name=profile.user_name, display_name=profile.display_name
        ),
        raise_application_error,
    )


@router.patch(
    "/me/profile",
    response_model=ProfileResponse,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 422, 503),
)
@inject
async def patch_profile(
    body: UpdateProfileRequest,
    actor: IdentityPrincipal,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityFacade],
) -> ProfileResponse:
    command = UpdateProfileCommand(
        actor_id=actor.user_id,
        display_name=body.display_name,
    )
    result = await module.execute(command)

    view = result.on_match(
        lambda profile: ProfileResponse(
            user_id=profile.user_id, user_name=profile.user_name, display_name=profile.display_name
        ),
        raise_application_error,
    )
    response.headers["Cache-Control"] = "no-store"
    return view
