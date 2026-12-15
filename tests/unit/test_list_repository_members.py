import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.shared.errors import HubApplicationError
from hub.application.source_control.repositories.queries import (
    ListRepositoryMembersHandler,
    ListRepositoryMembersQuery,
    ListRepositoryMembersReader,
)


def test_missing_repository_is_translated_at_query_handler_boundary():
    project_id, repository_id = uuid4(), uuid4()
    repository = AsyncMock(spec=ListRepositoryMembersReader)
    repository.list_repository_members.return_value = None

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            ListRepositoryMembersHandler(repository).execute(
                ListRepositoryMembersQuery(
                    project_id=project_id,
                    repository_id=repository_id,
                )
            )
        )

    assert error.value.code == "repository_not_found"
    repository.list_repository_members.assert_awaited_once_with(
        project_id=project_id,
        repository_id=repository_id,
    )
