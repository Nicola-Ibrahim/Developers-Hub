import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from hub.application.integrations.repository_provider_access import (
    get_provider_credential,
    get_repository_provider_access,
)
from hub.application.interfaces.integrations import (
    IntegrationRepository,
    ProviderCredential,
    ProviderCredentialError,
)
from hub.application.shared.errors import HubApplicationError
from hub.domain.integrations.integration import Provider, ProviderIntegration
from hub.domain.integrations.repository import Repository, RepositorySlug


def _repository(project_id, connector_id, *, connected=True):
    return Repository(
        id=uuid4(),
        project_id=project_id,
        integration_id=connector_id,
        provider=Provider.GITHUB,
        provider_repository_id="123",
        slug=RepositorySlug("owner/repository"),
        web_url="https://github.com/owner/repository",
        default_branch="main",
        connected=connected,
    )


def test_repository_provider_access_resolves_scoped_domain_records_and_credential():
    project_id, repository_id, connector_id = uuid4(), uuid4(), uuid4()
    domain_repository = Repository(
        id=repository_id,
        project_id=project_id,
        integration_id=connector_id,
        provider=Provider.GITHUB,
        provider_repository_id="123",
        slug=RepositorySlug("owner/repository"),
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )
    connector = ProviderIntegration(connector_id, project_id, Provider.GITHUB, "owner", uuid4())
    credential = ProviderCredential(access_token="secret")
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_repository_state.return_value = domain_repository
    repository.get_provider_integration.return_value = connector
    repository.get_provider_credential.return_value = credential

    access = asyncio.run(
        get_repository_provider_access(
            repository, project_id=project_id, repository_id=repository_id
        )
    )

    assert access.slug == "owner/repository"
    assert access.credential == credential
    repository.get_repository_state.assert_awaited_once_with(
        project_id=project_id, repository_id=repository_id
    )
    repository.get_provider_integration.assert_awaited_once_with(
        project_id=project_id, connector_id=connector_id
    )
    repository.get_provider_credential.assert_awaited_once_with(
        project_id=project_id, connector_id=connector_id
    )


def test_repository_provider_access_rejects_missing_repository_before_connector_lookup():
    project_id, repository_id = uuid4(), uuid4()
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_repository_state.return_value = None

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            get_repository_provider_access(
                repository, project_id=project_id, repository_id=repository_id
            )
        )

    assert error.value.code == "repository_not_found"
    repository.get_provider_integration.assert_not_awaited()
    repository.get_provider_credential.assert_not_awaited()


def test_repository_provider_access_rejects_disconnected_connector_before_secret_read():
    project_id, connector_id = uuid4(), uuid4()
    domain_repository = _repository(project_id, connector_id)
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_repository_state.return_value = domain_repository
    repository.get_provider_integration.return_value = ProviderIntegration(
        connector_id, project_id, Provider.GITHUB, "owner", uuid4(), connected=False
    )

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            get_repository_provider_access(
                repository, project_id=project_id, repository_id=domain_repository.id
            )
        )

    assert error.value.code == "connector_disconnected"
    repository.get_provider_credential.assert_not_awaited()


def test_repository_provider_access_rejects_credentialless_connector():
    project_id, connector_id = uuid4(), uuid4()
    domain_repository = _repository(project_id, connector_id)
    connector = ProviderIntegration(connector_id, project_id, Provider.GITHUB, "owner", uuid4())
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_repository_state.return_value = domain_repository
    repository.get_provider_integration.return_value = connector
    repository.get_provider_credential.return_value = None

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            get_repository_provider_access(
                repository, project_id=project_id, repository_id=domain_repository.id
            )
        )

    assert error.value.code == "connector_credential_unavailable"


@pytest.mark.parametrize(
    ("technical_code", "application_code"),
    [
        ("credential_encryption_unavailable", "credential_encryption_unavailable"),
        ("connector_credential_invalid", "connector_credential_invalid"),
        ("connector_credential_unavailable", "connector_credential_unavailable"),
    ],
)
def test_credential_protection_failures_are_mapped_at_application_boundary(
    technical_code, application_code
):
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_credential.side_effect = ProviderCredentialError(technical_code)

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(get_provider_credential(repository, project_id=uuid4(), connector_id=uuid4()))

    assert error.value.code == application_code
    assert error.value.kind == "unavailable"
