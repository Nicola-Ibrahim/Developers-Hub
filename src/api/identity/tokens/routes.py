"""Browser-facing personal token endpoints using Identity dispatch."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Query, Response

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
from api.identity.tokens.schemas import (
    CreatePersonalTokenRequest,
    PersonalTokenPageResponse,
    PersonalTokenResponse,
    PersonalTokenSecretResponse,
)
from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.list_personal_tokens.query import ListPersonalTokensQuery
from identity.application.api_tokens.revoke_personal_token.command import RevokePersonalTokenCommand
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.interfaces.dispatch import IdentityModule
from identity.domain.records import PersonalApiToken

router = APIRouter()


def _view(item: PersonalApiToken) -> PersonalTokenResponse:
    return PersonalTokenResponse(
        id=item.token_id,
        name=item.name,
        project_id=item.project_id,
        scopes=list(item.scopes),
        expires_at=item.expires_at,
        revoked_at=item.revoked_at,
    )


@router.get("/me/tokens", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503))
@inject
async def list_tokens(
    actor: IdentityPrincipal,
    response: Response,
    module: FromDishka[IdentityModule],
    project_id: Annotated[UUID | None, Query()] = None,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query()] = None,
    revoked: Annotated[bool | None, Query()] = None,
) -> PersonalTokenPageResponse:
    query = ListPersonalTokensQuery(
        actor_id=actor.user_id,
        project_id=project_id,
        limit=limit + 1,
        before=decode_cursor(cursor, parse_cursor_timestamp, UUID),
        revoked=revoked,
    )
    result = await module.query(query)
    values = result.on_match(lambda rows: rows, raise_application_error)
    next_cursor = None
    if len(values) > limit:
        last = values[limit - 1]
        next_cursor = encode_cursor(last.created_at.isoformat(), str(last.token_id))
    response.headers["Cache-Control"] = "no-store"
    return PersonalTokenPageResponse(
        items=[_view(item) for item in values[:limit]], next_cursor=next_cursor
    )


@router.post("/me/tokens", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503))
@inject
async def create_token(
    body: CreatePersonalTokenRequest,
    actor: IdentityPrincipal,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> PersonalTokenSecretResponse:
    command = CreatePersonalTokenCommand(
        actor_id=actor.user_id,
        project_id=actor.project_id,
        name=body.name,
        scopes=tuple(body.scopes),
        hours=body.hours,
    )
    result = await module.execute(command)

    view = result.on_match(
        lambda value: PersonalTokenSecretResponse(
            **_view(value.token).model_dump(), secret=value.secret
        ),
        raise_application_error,
    )
    response.headers["Cache-Control"] = "no-store"
    return view


@router.post(
    "/me/tokens/{token_id}/rotate",
    tags=["identity"],
    responses=error_responses(400, 401, 403, 404, 422, 503),
)
@inject
async def rotate_token(
    token_id: UUID,
    actor: IdentityPrincipal,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> PersonalTokenSecretResponse:
    actor_id = actor.user_id
    command = RotatePersonalTokenCommand(actor_id=actor_id, token_id=token_id)
    result = await module.execute(command)

    rotation = result.on_match(lambda value: value, raise_application_error)
    if not rotation.rotated or rotation.token is None or rotation.secret is None:
        raise APIError(404, "not_found", "Token not found")
    response.headers["Cache-Control"] = "no-store"
    return PersonalTokenSecretResponse(**_view(rotation.token).model_dump(), secret=rotation.secret)


@router.delete(
    "/me/tokens/{token_id}",
    status_code=204,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 404, 422, 503),
)
@inject
async def revoke_token(
    token_id: UUID,
    actor: IdentityPrincipal,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> Response:
    actor_id = actor.user_id
    command = RevokePersonalTokenCommand(actor_id=actor_id, token_id=token_id)
    result = await module.execute(command)

    revocation = result.on_match(lambda value: value, raise_application_error)
    if not revocation.revoked:
        raise APIError(404, "not_found", "Token not found")
    response.headers["Cache-Control"] = "no-store"
    response.status_code = 204
    return response
