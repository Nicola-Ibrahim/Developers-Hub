"""List Terraform stacks owned by one organization."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.infrastructure.terraform.create_terraform_stack import (
    TerraformStackResult,
    terraform_stack_result,
)
from hub.application.interfaces.infrastructure import TerraformStackRepository
from shared.mediator import AuthorizationMetadata, Query, query_handler


class ListTerraformStacksResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    items: tuple[TerraformStackResult, ...]


class ListTerraformStacksQuery(BaseModel, Query[ListTerraformStacksResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="infrastructure.terraform.list", resource="terraform_stack"
    )
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    organization_id: UUID


@query_handler(ListTerraformStacksQuery)
class ListTerraformStacksHandler:
    def __init__(self, stacks: TerraformStackRepository) -> None:
        self._stacks = stacks

    async def execute(self, query: ListTerraformStacksQuery) -> ListTerraformStacksResult:
        stacks = await self._stacks.list(organization_id=query.organization_id)
        return ListTerraformStacksResult(
            items=tuple(terraform_stack_result(stack) for stack in stacks)
        )
