"""Platform application handlers leave coarse permission checks to their hosts."""

import asyncio
from uuid import uuid4

from hub.application.resource_management.catalog.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resource_management.catalog.handler import (
    ReadCatalogQueryHandler,
)
from hub.application.resource_management.catalog.query import ListCatalogQuery


def test_catalog_handler_returns_catalog_without_rechecking_transport_scope() -> None:
    project_id = uuid4()

    result = asyncio.run(
        ReadCatalogQueryHandler(ApprovedPostgresCatalog()).execute(
            ListCatalogQuery(project_id=project_id)
        )
    )

    assert result.project_id == project_id
    assert result.templates
