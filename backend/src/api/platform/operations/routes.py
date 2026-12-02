"""Asynchronous operation progress routes."""

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends

from api.core.dependencies import platform_access
from api.core.errors import error_responses, raise_application_error
from api.platform.operations.schemas import OperationView
from devops_platform.application.interfaces.module import DeveloperPlatformModule
from devops_platform.application.resource_management.get_operation.query import (
    ReadOperation,
)
from devops_platform.application.shared.dto import AccessContext

router = APIRouter()
Access = Annotated[AccessContext, Depends(platform_access)]


@router.get(
    "/operations/{operation_id}",
    response_model=OperationView,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
    tags=["operations"],
)
@inject
async def operation(
    operation_id: UUID, access: Access, module: FromDishka[DeveloperPlatformModule]
) -> OperationView:
    message = ReadOperation(access=access, operation_id=operation_id)
    result = await module.query(message)
    return result.on_match(
        lambda value: OperationView.model_validate(asdict(value)), raise_application_error
    )
