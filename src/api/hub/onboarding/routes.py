"""Read and configure durable project onboarding."""

from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from api.core.dependencies import ProjectCredentials
from api.core.errors import error_responses, raise_application_error
from hub.application.onboarding.accept_merged_configuration import (
    AcceptMergedConfigurationCommand,
    AcceptMergedConfigurationResult,
)
from hub.application.onboarding.configure_deployment_environments import (
    ConfigureDeploymentEnvironmentsCommand,
    ConfigureDeploymentEnvironmentsResult,
)
from hub.application.onboarding.disconnect_delivery import (
    DisconnectDeliveryCommand,
    DisconnectDeliveryResult,
)
from hub.application.onboarding.get_configuration_pull_request_status import (
    ConfigurationPullRequestStatusResult,
    GetConfigurationPullRequestStatusQuery,
)
from hub.application.onboarding.get_project_onboarding import (
    GetProjectOnboardingQuery,
    ProjectOnboardingResult,
)
from hub.application.onboarding.list_hosting_blueprints import (
    HostingBlueprintResult,
    ListHostingBlueprintsQuery,
)
from hub.application.onboarding.propose_hosting_configuration import (
    ProposeHostingConfigurationCommand,
    ProposeHostingConfigurationResult,
)
from hub.application.onboarding.select_hosting_blueprint import (
    SelectHostingBlueprintCommand,
    SelectHostingBlueprintResult,
)
from hub.contracts import HubFacade

router = APIRouter(tags=["onboarding"])


class SelectHostingBlueprintBody(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    blueprint_id: str = Field(min_length=1, max_length=100)
    blueprint_version: str = Field(min_length=1, max_length=32)
    service_id: UUID
    source_preparation_id: UUID
    development_environment_id: UUID
    production_environment_id: UUID
    development_server_id: UUID
    production_server_id: UUID
    development_domain: str = Field(min_length=1, max_length=253)
    production_domain: str = Field(min_length=1, max_length=253)


class ConfigureDeploymentEnvironmentsBody(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    production_reviewer_ids: tuple[Annotated[int, Field(gt=0)], ...] = Field(
        min_length=1, max_length=6
    )


@router.get(
    "/projects/{project_id}/hosting-blueprints",
    response_model=list[HostingBlueprintResult],
    responses=error_responses(401, 403, 422, 503),
)
@inject
async def list_hosting_blueprints(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> list[HostingBlueprintResult]:
    query = ListHostingBlueprintsQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(lambda value: list(value.items), raise_application_error)


@router.get(
    "/projects/{project_id}/onboarding",
    response_model=ProjectOnboardingResult,
    responses=error_responses(401, 403, 404, 422, 503),
)
@inject
async def get_project_onboarding(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ProjectOnboardingResult:
    query = GetProjectOnboardingQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(lambda value: value, raise_application_error)


@router.get(
    "/projects/{project_id}/onboarding/configuration",
    response_model=ConfigurationPullRequestStatusResult,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def get_configuration_pull_request_status(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ConfigurationPullRequestStatusResult:
    query = GetConfigurationPullRequestStatusQuery(project_id=project_id)
    result = await module.query(query)
    return result.on_match(lambda value: value, raise_application_error)


@router.put(
    "/projects/{project_id}/onboarding/blueprint",
    response_model=SelectHostingBlueprintResult,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
)
@inject
async def select_hosting_blueprint(
    project_id: UUID,
    body: SelectHostingBlueprintBody,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> SelectHostingBlueprintResult:
    command = SelectHostingBlueprintCommand(
        project_id=project_id,
        blueprint_id=body.blueprint_id,
        blueprint_version=body.blueprint_version,
        service_id=body.service_id,
        source_preparation_id=body.source_preparation_id,
        development_environment_id=body.development_environment_id,
        production_environment_id=body.production_environment_id,
        development_server_id=body.development_server_id,
        production_server_id=body.production_server_id,
        development_domain=body.development_domain,
        production_domain=body.production_domain,
    )
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@router.post(
    "/projects/{project_id}/onboarding/configuration",
    response_model=ProposeHostingConfigurationResult,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
)
@inject
async def propose_hosting_configuration(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ProposeHostingConfigurationResult:
    command = ProposeHostingConfigurationCommand(project_id=project_id)
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@router.post(
    "/projects/{project_id}/onboarding/configuration/accept",
    response_model=AcceptMergedConfigurationResult,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
)
@inject
async def accept_merged_configuration(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> AcceptMergedConfigurationResult:
    command = AcceptMergedConfigurationCommand(project_id=project_id)
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@router.put(
    "/projects/{project_id}/onboarding/delivery",
    response_model=ConfigureDeploymentEnvironmentsResult,
    responses=error_responses(400, 401, 403, 404, 409, 422, 503),
)
@inject
async def configure_deployment_environments(
    project_id: UUID,
    body: ConfigureDeploymentEnvironmentsBody,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> ConfigureDeploymentEnvironmentsResult:
    command = ConfigureDeploymentEnvironmentsCommand(
        project_id=project_id,
        production_reviewer_ids=body.production_reviewer_ids,
    )
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@router.delete(
    "/projects/{project_id}/onboarding/delivery",
    response_model=DisconnectDeliveryResult,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def disconnect_delivery_management(
    project_id: UUID,
    _credentials: ProjectCredentials,
    module: FromDishka[HubFacade],
) -> DisconnectDeliveryResult:
    command = DisconnectDeliveryCommand(project_id=project_id)
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)
