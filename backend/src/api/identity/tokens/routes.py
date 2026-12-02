"""Browser-facing personal token endpoints using Identity dispatch."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Header, Query, Request, Response

from api.core.errors import APIError, error_responses, raise_application_error
from api.identity.authentication.credentials import (
    CSRF_HEADER,
)
from api.identity.tokens.schemas import CreateTokenBody, PersonalTokenSecretView, PersonalTokenView
from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.list_personal_tokens.query import ListPersonalTokensQuery
from identity.application.api_tokens.revoke_personal_token.command import RevokePersonalTokenCommand
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.interfaces.dispatch import IdentityModule
from identity.domain.records import PersonalApiToken

router = APIRouter()


def _view(item: PersonalApiToken) -> PersonalTokenView:
    return PersonalTokenView(
        id=item.token_id,
        name=item.name,
        projectId=item.project_id,
        scopes=list(item.scopes),
        expiresAt=item.expires_at.isoformat(),
        revokedAt=item.revoked_at.isoformat() if item.revoked_at else None,
    )


@router.get("/me/tokens", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503))
@inject
async def list_tokens(
    request: Request,
    response: Response,
    module: FromDishka[IdentityModule],
    project_id: Annotated[UUID | None, Query(alias="projectId")] = None,
) -> list[PersonalTokenView]:
    query = ListPersonalTokensQuery(
        actor_id=request.state.identity_principal.user_id, project_id=project_id
    )
    result = await module.query(query)

    views = result.on_match(lambda items: [_view(item) for item in items], raise_application_error)
    response.headers["Cache-Control"] = "no-store"
    return views


@router.post("/me/tokens", tags=["identity"], responses=error_responses(400, 401, 403, 422, 503))
@inject
async def create_token(
    body: CreateTokenBody,
    request: Request,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> PersonalTokenSecretView:
    actor = request.state.identity_principal
    command = CreatePersonalTokenCommand(
        actor_id=actor.user_id,
        project_id=actor.project_id,
        name=body.name,
        scopes=tuple(body.scopes),
        hours=body.hours,
    )
    result = await module.execute(command)

    view = result.on_match(
        lambda value: PersonalTokenSecretView(**_view(value[0]).model_dump(), secret=value[1]),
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
    request: Request,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> PersonalTokenSecretView:
    actor_id = request.state.identity_principal.user_id
    command = RotatePersonalTokenCommand(actor_id=actor_id, token_id=token_id)
    result = await module.execute(command)

    issued_token = result.on_match(lambda value: value, raise_application_error)
    if issued_token is None:
        raise APIError(404, "not_found", "Token not found")
    response.headers["Cache-Control"] = "no-store"
    return PersonalTokenSecretView(**_view(issued_token[0]).model_dump(), secret=issued_token[1])


@router.delete(
    "/me/tokens/{token_id}",
    status_code=204,
    tags=["identity"],
    responses=error_responses(400, 401, 403, 404, 422, 503),
)
@inject
async def revoke_token(
    token_id: UUID,
    request: Request,
    response: Response,
    _csrf_token: Annotated[str, Header(alias=CSRF_HEADER)],
    module: FromDishka[IdentityModule],
) -> Response:
    actor_id = request.state.identity_principal.user_id
    command = RevokePersonalTokenCommand(actor_id=actor_id, token_id=token_id)
    result = await module.execute(command)

    revoked = result.on_match(lambda value: value, raise_application_error)
    if not revoked:
        raise APIError(404, "not_found", "Token not found")
    response.headers["Cache-Control"] = "no-store"
    response.status_code = 204
    return response
