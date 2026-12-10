"""Approved PostgreSQL options and availability policy."""

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.shared.errors import HubApplicationError
from shared.mediator import AuthorizationMetadata, Query, query_handler


@dataclass(frozen=True)
class ResourceSize:
    id: str
    cpu_millis: int
    memory_bytes: int
    storage_bytes: int
    storage_enforcement: str = "reservation_only"


@dataclass(frozen=True)
class PostgresOption:
    template_id: str = "postgres"
    version: str = "16"
    target_id: str = "local"
    size: ResourceSize = ResourceSize("small", 500, 536870912, 1073741824)
    max_lifetime_seconds: int = 86400
    requestable: bool = False
    unavailable_reason: str | None = "provider_not_implemented"


class CatalogResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    templates: tuple[PostgresOption, ...] = ()
    message: str = "No verified provisioning provider is enabled; requests are disabled"


class ApprovedPostgresCatalog:
    def __init__(self, options: tuple[PostgresOption, ...] = (PostgresOption(),)) -> None:
        self.options = options

    def require_option(
        self, *, template_id: str, version: str, target_id: str, size_id: str
    ) -> PostgresOption:
        for option in self.options:
            if (option.template_id, option.version, option.target_id, option.size.id) == (
                template_id,
                version,
                target_id,
                size_id,
            ):
                if not option.requestable:
                    raise HubApplicationError(
                        "provider_unavailable",
                        "Provisioning is not enabled for this option",
                        kind="unavailable",
                    )
                return option
        raise HubApplicationError(
            "unsupported_option", "Unsupported catalog option", kind="invalid"
        )


class ListCatalogQuery(BaseModel, Query[CatalogResult]):
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="resources.catalog.list", resource="catalog"
    )

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID


@query_handler(ListCatalogQuery)
class ReadCatalogQueryHandler:
    def __init__(self, catalog: ApprovedPostgresCatalog) -> None:
        self.catalog = catalog

    async def execute(self, query: ListCatalogQuery) -> CatalogResult:
        return CatalogResult(project_id=query.project_id, templates=self.catalog.options)
