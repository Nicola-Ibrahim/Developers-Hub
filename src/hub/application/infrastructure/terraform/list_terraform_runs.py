"""List Terraform plan and apply history for one organization stack."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.infrastructure.terraform.request_terraform_plan import (
    TerraformRunResult,
    terraform_run_result,
)
from hub.application.interfaces.infrastructure import TerraformRunRepository
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListTerraformRunsResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[TerraformRunResult, ...]


class ListTerraformRunsQuery(BaseModel, Query[ListTerraformRunsResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="infrastructure.terraform.run.list", resource="terraform_stack"
    )
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    organization_id: UUID
    stack_id: UUID


@query_handler(ListTerraformRunsQuery)
class ListTerraformRunsHandler:
    def __init__(self, runs: TerraformRunRepository) -> None:
        self._runs = runs

    async def execute(self, query: ListTerraformRunsQuery) -> ListTerraformRunsResult:
        runs = await self._runs.list_for_stack(
            organization_id=query.organization_id,
            stack_id=query.stack_id,
        )
        return ListTerraformRunsResult(items=tuple(terraform_run_result(run) for run in runs))
