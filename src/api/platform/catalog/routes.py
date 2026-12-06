"""Approved resource catalog routes."""

from dataclasses import asdict
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter

from api.core.dependencies import ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from api.platform.catalog.schemas import CatalogResponse, PostgresOptionView
from hub.application.interfaces.module import PlatformModule
from hub.application.resource_management.catalog.query import ListCatalogQuery

router = APIRouter()


@router.get(
    "/projects/{project_id}/catalog",
    response_model=CatalogResponse,
    responses=error_responses(400, 401, 403, 409, 422, 503),
    tags=["catalog"],
)
@inject
async def catalog(
    project_id: UUID, _credentials: ProjectCredentials, module: FromDishka[PlatformModule]
) -> CatalogResponse:
    query = ListCatalogQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(
        lambda catalog: CatalogResponse(
            project_id=catalog.project_id,
            templates=[
                PostgresOptionView.model_validate(asdict(option)) for option in catalog.templates
            ],
            message=catalog.message,
        ),
        raise_application_error,
    )
