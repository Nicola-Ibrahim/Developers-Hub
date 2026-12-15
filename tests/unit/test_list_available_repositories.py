import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.interfaces.source_control import GitHubInstallation, GitHubRepository
from hub.application.shared.errors import HubApplicationError
from hub.application.source_control.repositories.queries import (
    ListAvailableRepositoriesHandler,
    ListAvailableRepositoriesQuery,
)
from hub.domain.source_control.connection import SourceControlConnection, SourceControlProvider


def test_available_repository_listing_excludes_connected_repositories_only():
    project_id, connector_id = uuid4(), uuid4()
    credential = GitHubInstallation(installation_id=37)
    repository = AsyncMock()
    repository.get_source_control_connection.return_value = SourceControlConnection(
        connector_id,
        project_id,
        SourceControlProvider.GITHUB,
        "team",
        uuid4(),
        installation_id=456,
        account_id=789,
    )
    repository.get_installation.return_value = credential
    repository.connected_provider_repository_ids.return_value = frozenset({"connected-id"})
    github = AsyncMock()
    github.list_repositories.return_value = (
        GitHubRepository(
            provider_repository_id="connected-id",
            slug="team/connected",
            web_url="https://github.com/team/connected",
            default_branch="main",
            private=True,
        ),
        GitHubRepository(
            provider_repository_id="disconnected-id",
            slug="team/disconnected",
            web_url="https://github.com/team/disconnected",
            default_branch="main",
            private=False,
        ),
    )
    handler = ListAvailableRepositoriesHandler(repository, github)

    external_call = asyncio.run(
        handler.prepare_external(
            ListAvailableRepositoriesQuery(project_id=project_id, connector_id=connector_id)
        )
    )
    result = asyncio.run(external_call.execute())

    assert [item.provider_repository_id for item in result.items] == ["disconnected-id"]
    repository.connected_provider_repository_ids.assert_awaited_once_with(
        project_id=project_id, connector_id=connector_id
    )
    github.list_repositories.assert_awaited_once_with(credential)


def test_available_repository_listing_rejects_missing_connector_before_loading_credential():
    repository = AsyncMock()
    repository.get_source_control_connection.return_value = None
    handler = ListAvailableRepositoriesHandler(repository, AsyncMock())

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            handler.prepare_external(
                ListAvailableRepositoriesQuery(project_id=uuid4(), connector_id=uuid4())
            )
        )

    assert error.value.code == "connector_not_found"
    repository.get_installation.assert_not_awaited()
