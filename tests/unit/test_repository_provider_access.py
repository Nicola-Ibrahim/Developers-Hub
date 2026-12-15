import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.interfaces.source_control import (
    GitHubInstallation,
    SourceControlRepository,
)
from hub.application.shared.errors import HubApplicationError
from hub.application.source_control.repositories.provider_access import (
    get_repository_provider_access,
)
from hub.domain.source_control.connected_repository import ConnectedRepository, RepositorySlug
from hub.domain.source_control.connection import SourceControlConnection, SourceControlProvider


def _repository(project_id, connector_id, *, connected=True):
    return ConnectedRepository(
        id=uuid4(),
        project_id=project_id,
        connection_id=connector_id,
        provider=SourceControlProvider.GITHUB,
        provider_repository_id="123",
        slug=RepositorySlug("owner/repository"),
        web_url="https://github.com/owner/repository",
        default_branch="main",
        connected=connected,
    )


def test_repository_provider_access_resolves_scoped_domain_records_and_credential():
    project_id, repository_id, connector_id = uuid4(), uuid4(), uuid4()
    domain_repository = ConnectedRepository(
        id=repository_id,
        project_id=project_id,
        connection_id=connector_id,
        provider=SourceControlProvider.GITHUB,
        provider_repository_id="123",
        slug=RepositorySlug("owner/repository"),
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )
    connector = SourceControlConnection(
        connector_id,
        project_id,
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
    )
    credential = GitHubInstallation(installation_id=456)
    repository = AsyncMock(spec=SourceControlRepository)
    repository.get_repository_state.return_value = domain_repository
    repository.get_source_control_connection.return_value = connector
    repository.get_installation.return_value = credential

    access = asyncio.run(
        get_repository_provider_access(
            repository, project_id=project_id, repository_id=repository_id
        )
    )

    assert access.slug == "owner/repository"
    assert access.installation == credential
    repository.get_repository_state.assert_awaited_once_with(
        project_id=project_id, repository_id=repository_id
    )
    repository.get_source_control_connection.assert_awaited_once_with(
        project_id=project_id, connector_id=connector_id
    )
    repository.get_installation.assert_awaited_once_with(
        project_id=project_id, connector_id=connector_id
    )


def test_repository_provider_access_rejects_missing_repository_before_connector_lookup():
    project_id, repository_id = uuid4(), uuid4()
    repository = AsyncMock(spec=SourceControlRepository)
    repository.get_repository_state.return_value = None

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            get_repository_provider_access(
                repository, project_id=project_id, repository_id=repository_id
            )
        )

    assert error.value.code == "repository_not_found"
    repository.get_source_control_connection.assert_not_awaited()
    repository.get_installation.assert_not_awaited()


def test_repository_provider_access_rejects_disconnected_connector_before_secret_read():
    project_id, connector_id = uuid4(), uuid4()
    domain_repository = _repository(project_id, connector_id)
    repository = AsyncMock(spec=SourceControlRepository)
    repository.get_repository_state.return_value = domain_repository
    repository.get_source_control_connection.return_value = SourceControlConnection(
        connector_id, project_id, SourceControlProvider.GITHUB, "owner", uuid4(), connected=False
    )

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            get_repository_provider_access(
                repository, project_id=project_id, repository_id=domain_repository.id
            )
        )

    assert error.value.code == "connector_disconnected"
    repository.get_installation.assert_not_awaited()


def test_repository_provider_access_rejects_credentialless_connector():
    project_id, connector_id = uuid4(), uuid4()
    domain_repository = _repository(project_id, connector_id)
    connector = SourceControlConnection(
        connector_id,
        project_id,
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
    )
    repository = AsyncMock(spec=SourceControlRepository)
    repository.get_repository_state.return_value = domain_repository
    repository.get_source_control_connection.return_value = connector
    repository.get_installation.return_value = None

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            get_repository_provider_access(
                repository, project_id=project_id, repository_id=domain_repository.id
            )
        )

    assert error.value.code == "connector_credential_unavailable"
