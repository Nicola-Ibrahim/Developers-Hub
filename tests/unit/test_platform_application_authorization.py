"""Platform application handlers leave coarse permission checks to their hosts."""

import asyncio
from uuid import uuid4

from hub.application.resources.catalog import (
    ApprovedPostgresCatalog,
    ListCatalogQuery,
    ReadCatalogQueryHandler,
)


def test_catalog_handler_returns_catalog_without_rechecking_transport_scope() -> None:
    project_id = uuid4()

    result = asyncio.run(
        ReadCatalogQueryHandler(ApprovedPostgresCatalog()).execute(
            ListCatalogQuery(project_id=project_id)
        )
    )

    assert result.project_id == project_id
    assert result.templates
