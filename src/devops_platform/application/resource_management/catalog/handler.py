"""Catalog read workflow."""

from devops_platform.application.resource_management.catalog.catalog import ApprovedPostgresCatalog
from devops_platform.application.resource_management.catalog.query import ReadCatalog
from devops_platform.application.shared.dto import CatalogResult
from shared.mediator import QueryHandler


class ReadCatalogQueryHandler(QueryHandler[ReadCatalog]):
    def __init__(self, catalog: ApprovedPostgresCatalog | None = None) -> None:
        self.catalog = catalog if catalog is not None else ApprovedPostgresCatalog()

    async def execute(self, query: ReadCatalog) -> CatalogResult:
        return CatalogResult(project_id=query.access.project_id, templates=self.catalog.options)
