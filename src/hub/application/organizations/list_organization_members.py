"""List active members of an organization for its administrators and members."""

from abc import ABC, abstractmethod
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.domain.organizations.organization import OrganizationMembership
from shared.mediator import AuthorizationMetadata, Query, query_handler


class OrganizationMemberDetails(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    user_id: UUID
    role: str


class ListOrganizationMembersResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    items: tuple[OrganizationMemberDetails, ...]


class OrganizationMembersReader(ABC):
    @abstractmethod
    async def list_members(self, organization_id: UUID) -> tuple[OrganizationMembership, ...]: ...


class ListOrganizationMembersQuery(BaseModel, Query[ListOrganizationMembersResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="organizations.members.list", resource="organization"
    )
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    organization_id: UUID


@query_handler(ListOrganizationMembersQuery)
class ListOrganizationMembersHandler:
    def __init__(self, reader: OrganizationMembersReader) -> None:
        self._reader = reader

    async def execute(self, query: ListOrganizationMembersQuery) -> ListOrganizationMembersResult:
        members = await self._reader.list_members(query.organization_id)
        return ListOrganizationMembersResult(
            items=tuple(
                OrganizationMemberDetails(user_id=member.user_id, role=member.role.value)
                for member in members
            )
        )
