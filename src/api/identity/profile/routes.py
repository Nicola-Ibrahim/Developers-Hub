"""Browser-only self-service profile and security history."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Query, Response
from pydantic import AwareDatetime

from api.core.dependencies import IdentityPrincipal
from api.core.errors import APIError, error_responses, raise_application_error
from api.core.pagination import (
    DEFAULT_PAGE_SIZE,
    PageLimit,
    decode_cursor,
    encode_cursor,
    parse_cursor_timestamp,
)
from api.identity.authentication.credentials import (
    CSRF_HEADER,
)
from api.identity.profile.schemas import (
    ProfileResponse,
    SecurityActivityPageResponse,
    SecurityActivityResponse,
    UpdateProfileRequest,
)
from identity.application.interfaces.dispatch import IdentityModule
from identity.application.profile.read_profile.query import ProfileQuery
from identity.application.profile.security_history.query import SecurityHistoryQuery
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
    module: FromDishka[IdentityModule],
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
    module: FromDishka[IdentityModule],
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


@router.get(
    "/me/security-history",
    tags=["identity"],
    responses=error_responses(400, 401, 403, 422, 503),
)
@inject
async def security_history(
    actor: IdentityPrincipal,
    response: Response,
    module: FromDishka[IdentityModule],
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    since: Annotated[AwareDatetime | None, Query()] = None,
    until: Annotated[AwareDatetime | None, Query()] = None,
) -> SecurityActivityPageResponse:
    if since is not None and until is not None and since > until:
        raise APIError(400, "invalid_time_range", "The start time must precede the end time")
    response.headers["Cache-Control"] = "no-store"
    query = SecurityHistoryQuery(
        actor_id=actor.user_id,
        limit=limit + 1,
        before=decode_cursor(cursor, parse_cursor_timestamp, UUID),
        action=action,
        since=since,
        until=until,
    )
    result = await module.query(query)
    values = result.on_match(lambda rows: rows, raise_application_error)
    last = values[limit - 1] if len(values) > limit else None
    return SecurityActivityPageResponse(
        items=[
            SecurityActivityResponse(
                id=item.id, action=item.action, outcome=item.outcome, created_at=item.created_at
            )
            for item in values[:limit]
        ],
        next_cursor=encode_cursor(last.created_at.isoformat(), str(last.id)) if last else None,
    )
