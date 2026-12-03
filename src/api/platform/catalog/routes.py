"""Approved resource catalog routes."""

from dataclasses import asdict

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter

from api.core.dependencies import ProjectAccess
from api.core.errors import error_responses, raise_application_error
from api.platform.catalog.schemas import CatalogResponse, PostgresOptionView
from devops_platform.application.interfaces.module import DeveloperPlatformModule
from devops_platform.application.resource_management.catalog.query import ReadCatalog

router = APIRouter()


@router.get(
    "/projects/{project_id}/catalog",
    response_model=CatalogResponse,
    responses=error_responses(400, 401, 403, 409, 422, 503),
    tags=["catalog"],
)
@inject
async def catalog(
    access: ProjectAccess, module: FromDishka[DeveloperPlatformModule]
) -> CatalogResponse:
    message = ReadCatalog(access=access)
    result = await module.query(message)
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
