"""Platform application handlers leave coarse permission checks to their hosts."""

import asyncio
from uuid import uuid4

from hub.application.resource_management.catalog.catalog import (
    ApprovedPostgresCatalog,
)
from hub.application.resource_management.catalog.handler import (
    ReadCatalogQueryHandler,
)
from hub.application.resource_management.catalog.query import ListCatalog
from hub.application.shared.dto import AccessContext


def test_catalog_handler_returns_catalog_without_rechecking_transport_scope() -> None:
    access = AccessContext(
        user_id=uuid4(),
        project_id=uuid4(),
        role="developer",
        scopes=frozenset(),
    )

    result = asyncio.run(
        ReadCatalogQueryHandler(ApprovedPostgresCatalog()).execute(ListCatalog(access=access))
    )

    assert result.project_id == access.project_id
    assert result.templates
