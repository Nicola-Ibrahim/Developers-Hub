"""Organization-scoped customer VPS onboarding endpoints."""

from typing import Literal
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from api.core.dependencies import Credentials
from api.core.errors import error_responses, raise_application_error
from hub.application.infrastructure.connections.connect_aws_account import (
    AwsCustomerConnectionResult,
    ConnectAwsAccountCommand,
)
from hub.application.infrastructure.servers.configure_server import (
    ConfigureServerCommand,
    ServerConfigurationResult,
)
from hub.application.infrastructure.servers.disconnect_server import DisconnectServerCommand
from hub.application.infrastructure.servers.get_server import GetServerQuery
from hub.application.infrastructure.servers.get_server_configuration import (
    GetServerConfigurationQuery,
)
from hub.application.infrastructure.servers.get_server_verification import (
    GetServerVerificationQuery,
)
from hub.application.infrastructure.servers.list_servers import ListServersQuery
from hub.application.infrastructure.servers.register_server import (
    CustomerVpsResult,
    RegisterServerCommand,
)
from hub.application.infrastructure.servers.verify_server import (
    ServerVerificationResult,
    VerifyServerCommand,
)
from hub.application.infrastructure.terraform.approve_terraform_plan import (
    ApproveTerraformPlanCommand,
)
from hub.application.infrastructure.terraform.create_terraform_stack import (
    CreateTerraformStackCommand,
    TerraformStackResult,
)
from hub.application.infrastructure.terraform.disconnect_terraform_stack import (
    DisconnectTerraformStackCommand,
)
from hub.application.infrastructure.terraform.get_terraform_run import GetTerraformRunQuery
from hub.application.infrastructure.terraform.get_terraform_stack import GetTerraformStackQuery
from hub.application.infrastructure.terraform.list_terraform_runs import (
    ListTerraformRunsQuery,
    ListTerraformRunsResult,
)
from hub.application.infrastructure.terraform.list_terraform_stacks import (
    ListTerraformStacksQuery,
    ListTerraformStacksResult,
)
from hub.application.infrastructure.terraform.request_terraform_plan import (
    RequestTerraformPlanCommand,
    TerraformRunResult,
)
from hub.application.interfaces.infrastructure import MAX_SSH_PRIVATE_KEY_LENGTH
from hub.contracts import HubFacade

router = APIRouter(tags=["infrastructure"])
terraform_router = APIRouter(tags=["customer Terraform infrastructure"])


class ConnectAwsAccountBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role_arn: str = Field(min_length=1, max_length=640)
    external_id: str = Field(min_length=16, max_length=128, repr=False)
    region: str = Field(min_length=1, max_length=40)
    state_bucket: str = Field(min_length=3, max_length=63)
    state_key_prefix: str = Field(min_length=1, max_length=500)


class CreateTerraformStackBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    connection_id: UUID
    name: str = Field(min_length=2, max_length=40)
    ssh_public_key: str = Field(min_length=32, max_length=16_384, repr=False)
    management_cidr: str = Field(min_length=9, max_length=18)
    network_cidr: str = Field(default="10.240.0.0/16", min_length=10, max_length=18)
    instance_type: str = Field(default="t3.medium", min_length=3, max_length=40)
    database_storage_gib: int = Field(default=100, ge=20, le=1000)


class ApproveTerraformPlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    plan_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    acknowledge_customer_cloud_costs: Literal[True]


class RegisterServerBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=100)
    hostname: str = Field(min_length=1, max_length=253)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=32)
    host_key_fingerprint: str = Field(pattern=r"^SHA256:[A-Za-z0-9+/]{43}$")
    private_key: SecretStr = Field(max_length=MAX_SSH_PRIVATE_KEY_LENGTH, repr=False)


@router.post(
    "/organizations/{organization_id}/servers",
    response_model=CustomerVpsResult,
    status_code=201,
    responses=error_responses(400, 401, 403, 409, 422, 503),
)
@inject
async def register_server(
    organization_id: UUID,
    body: RegisterServerBody,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> CustomerVpsResult:
    command = RegisterServerCommand(organization_id=organization_id, **body.model_dump())
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@router.get(
    "/organizations/{organization_id}/servers",
    response_model=list[CustomerVpsResult],
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_servers(
    organization_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> list[CustomerVpsResult]:
    result = await module.query(ListServersQuery(organization_id=organization_id))
    return result.on_match(lambda value: list(value.items), raise_application_error)


@router.get(
    "/organizations/{organization_id}/servers/{server_id}",
    response_model=CustomerVpsResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_server(
    organization_id: UUID,
    server_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> CustomerVpsResult:
    result = await module.query(
        GetServerQuery(organization_id=organization_id, server_id=server_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@router.post(
    "/organizations/{organization_id}/servers/{server_id}/verify",
    response_model=ServerVerificationResult,
    status_code=202,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def verify_server(
    organization_id: UUID,
    server_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> ServerVerificationResult:
    result = await module.execute(
        VerifyServerCommand(organization_id=organization_id, server_id=server_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@router.get(
    "/organizations/{organization_id}/servers/{server_id}/verification",
    response_model=ServerVerificationResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_server_verification(
    organization_id: UUID,
    server_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> ServerVerificationResult:
    result = await module.query(
        GetServerVerificationQuery(organization_id=organization_id, server_id=server_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@router.post(
    "/organizations/{organization_id}/servers/{server_id}/configure",
    response_model=ServerConfigurationResult,
    status_code=202,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def configure_server(
    organization_id: UUID,
    server_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> ServerConfigurationResult:
    result = await module.execute(
        ConfigureServerCommand(organization_id=organization_id, server_id=server_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@router.get(
    "/organizations/{organization_id}/servers/{server_id}/configuration",
    response_model=ServerConfigurationResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_server_configuration(
    organization_id: UUID,
    server_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> ServerConfigurationResult:
    result = await module.query(
        GetServerConfigurationQuery(organization_id=organization_id, server_id=server_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@router.delete(
    "/organizations/{organization_id}/servers/{server_id}",
    response_model=CustomerVpsResult,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def disconnect_server(
    organization_id: UUID,
    server_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> CustomerVpsResult:
    result = await module.execute(
        DisconnectServerCommand(organization_id=organization_id, server_id=server_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.post(
    "/organizations/{organization_id}/aws-connections",
    response_model=AwsCustomerConnectionResult,
    status_code=201,
    responses=error_responses(401, 403, 409, 422, 503),
)
@inject
async def connect_aws_account(
    organization_id: UUID,
    body: ConnectAwsAccountBody,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> AwsCustomerConnectionResult:
    command = ConnectAwsAccountCommand(organization_id=organization_id, **body.model_dump())
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.post(
    "/organizations/{organization_id}/terraform-stacks",
    response_model=TerraformStackResult,
    status_code=201,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def create_terraform_stack(
    organization_id: UUID,
    body: CreateTerraformStackBody,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> TerraformStackResult:
    command = CreateTerraformStackCommand(
        organization_id=organization_id,
        **body.model_dump(),
    )
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.get(
    "/organizations/{organization_id}/terraform-stacks",
    response_model=ListTerraformStacksResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_terraform_stacks(
    organization_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> ListTerraformStacksResult:
    result = await module.query(ListTerraformStacksQuery(organization_id=organization_id))
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.get(
    "/organizations/{organization_id}/terraform-stacks/{stack_id}",
    response_model=TerraformStackResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_terraform_stack(
    organization_id: UUID,
    stack_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> TerraformStackResult:
    result = await module.query(
        GetTerraformStackQuery(organization_id=organization_id, stack_id=stack_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.delete(
    "/organizations/{organization_id}/terraform-stacks/{stack_id}",
    response_model=TerraformStackResult,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def disconnect_terraform_stack(
    organization_id: UUID,
    stack_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> TerraformStackResult:
    command = DisconnectTerraformStackCommand(
        organization_id=organization_id,
        stack_id=stack_id,
    )
    result = await module.execute(command)
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.post(
    "/organizations/{organization_id}/terraform-stacks/{stack_id}/plans",
    response_model=TerraformRunResult,
    status_code=202,
    responses=error_responses(401, 403, 404, 409, 503),
)
@inject
async def request_terraform_plan(
    organization_id: UUID,
    stack_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> TerraformRunResult:
    result = await module.execute(
        RequestTerraformPlanCommand(organization_id=organization_id, stack_id=stack_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.get(
    "/organizations/{organization_id}/terraform-stacks/{stack_id}/runs",
    response_model=ListTerraformRunsResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def list_terraform_runs(
    organization_id: UUID,
    stack_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> ListTerraformRunsResult:
    result = await module.query(
        ListTerraformRunsQuery(organization_id=organization_id, stack_id=stack_id)
    )
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.get(
    "/organizations/{organization_id}/terraform-stacks/{stack_id}/runs/{run_id}",
    response_model=TerraformRunResult,
    responses=error_responses(401, 403, 404, 503),
)
@inject
async def get_terraform_run(
    organization_id: UUID,
    stack_id: UUID,
    run_id: UUID,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> TerraformRunResult:
    result = await module.query(
        GetTerraformRunQuery(
            organization_id=organization_id,
            stack_id=stack_id,
            run_id=run_id,
        )
    )
    return result.on_match(lambda value: value, raise_application_error)


@terraform_router.post(
    "/organizations/{organization_id}/terraform-stacks/{stack_id}/runs/{run_id}/approve",
    response_model=TerraformRunResult,
    status_code=202,
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
@inject
async def approve_terraform_plan(
    organization_id: UUID,
    stack_id: UUID,
    run_id: UUID,
    body: ApproveTerraformPlanBody,
    _credentials: Credentials,
    module: FromDishka[HubFacade],
) -> TerraformRunResult:
    result = await module.execute(
        ApproveTerraformPlanCommand(
            organization_id=organization_id,
            stack_id=stack_id,
            run_id=run_id,
            plan_digest=body.plan_digest,
            acknowledge_customer_cloud_costs=body.acknowledge_customer_cloud_costs,
        )
    )
    return result.on_match(lambda value: value, raise_application_error)
