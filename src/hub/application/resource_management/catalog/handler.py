"""Catalog read workflow."""

from hub.application.resource_management.catalog.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resource_management.catalog.query import ListCatalogQuery
from hub.application.shared.dto import CatalogResult
from shared.mediator import query_handler


@query_handler(ListCatalogQuery)
class ReadCatalogQueryHandler:
    def __init__(self, catalog: ApprovedPostgresCatalog) -> None:
        self.catalog = catalog

    async def execute(self, query: ListCatalogQuery) -> CatalogResult:
        assert query.project_id is not None
        return CatalogResult(project_id=query.project_id, templates=self.catalog.options)
