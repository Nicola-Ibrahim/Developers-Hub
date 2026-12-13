import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, call
from uuid import uuid4

import pytest
from pydantic import SecretStr

from hub.application.integrations.connect_provider import (
    ConnectProviderCommand,
    ConnectProviderHandler,
)
from hub.application.integrations.connect_repository import (
    ConnectRepositoryCommand,
    ConnectRepositoryHandler,
)
from hub.application.integrations.disconnect_provider import (
    DisconnectProviderCommand,
    DisconnectProviderHandler,
)
from hub.application.integrations.disconnect_repository import (
    DisconnectRepositoryCommand,
    DisconnectRepositoryHandler,
)
from hub.application.interfaces.integrations import IntegrationRepository, ProviderCredential
from hub.application.shared.errors import HubApplicationError
from hub.domain.errors import DomainError
from hub.domain.integrations.integration import Provider, ProviderIntegration
from identity.contracts import AuthenticatedPrincipal


def test_disconnect_handler_persists_domain_lifecycle_without_deleting_identity() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    repositories = (
        integration.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="123",
            slug="owner/repository",
            web_url="https://github.com/owner/repository",
            default_branch="main",
        ),
    )
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration.return_value = integration
    repository.list_repositories_for_connector.return_value = repositories
    repository.save_repository.return_value = True
    repository.disconnect_provider.return_value = True
    handler = DisconnectProviderHandler(repository)

    result = asyncio.run(
        handler.execute(
            DisconnectProviderCommand(
                project_id=integration.project_id, connector_id=integration.id
            )
        )
    )

    persisted = repository.disconnect_provider.await_args.args[0]
    assert not persisted.connected
    assert persisted.id == integration.id
    assert persisted.project_id == integration.project_id
    assert result.connector_id == integration.id
    disconnected_repository = repository.save_repository.await_args.args[0]
    assert disconnected_repository.id == repositories[0].id
    assert not disconnected_repository.connected
    repository.list_repositories_for_connector.assert_awaited_once_with(
        project_id=integration.project_id, connector_id=integration.id
    )
    repository.revoke_all_repository_access.assert_awaited_once_with(
        project_id=integration.project_id, repository_id=repositories[0].id
    )
    assert repository.mock_calls == [
        call.get_provider_integration(
            project_id=integration.project_id, connector_id=integration.id
        ),
        call.list_repositories_for_connector(
            project_id=integration.project_id, connector_id=integration.id
        ),
        call.save_repository(disconnected_repository),
        call.revoke_all_repository_access(
            project_id=integration.project_id,
            repository_id=repositories[0].id,
        ),
        call.disconnect_provider(persisted),
    ]


def test_disconnect_handler_clears_grants_for_already_disconnected_repositories() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    disconnected_repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    ).disconnect()
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration.return_value = integration.disconnect()
    repository.list_repositories_for_connector.return_value = (disconnected_repository,)

    asyncio.run(
        DisconnectProviderHandler(repository).execute(
            DisconnectProviderCommand(
                project_id=integration.project_id, connector_id=integration.id
            )
        )
    )

    repository.save_repository.assert_awaited_once_with(disconnected_repository)
    repository.revoke_all_repository_access.assert_awaited_once_with(
        project_id=integration.project_id, repository_id=disconnected_repository.id
    )


def test_disconnect_handler_reports_missing_connector_at_application_boundary() -> None:
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration.return_value = None

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            DisconnectProviderHandler(repository).execute(
                DisconnectProviderCommand(project_id=uuid4(), connector_id=uuid4())
            )
        )

    assert error.value.code == "connector_not_found"
    repository.list_repositories_for_connector.assert_not_awaited()


def test_provider_integration_can_only_reconnect_after_disconnection() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())

    with pytest.raises(DomainError):
        integration.reconnect(connected_by=uuid4())

    reconnected = integration.disconnect().reconnect(connected_by=uuid4())
    assert reconnected.connected
    assert reconnected.id == integration.id
    assert reconnected.external_account_id == integration.external_account_id


def test_connect_provider_reactivates_existing_connector_identity() -> None:
    actor_id = uuid4()
    disconnected = ProviderIntegration(
        uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4(), connected=False
    )
    provider_result = ProviderIntegration(
        uuid4(), disconnected.project_id, Provider.GITHUB, "owner", actor_id
    )
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration_by_account.return_value = disconnected
    handler = ConnectProviderHandler(
        repository,
        AsyncMock(),
        AuthenticatedPrincipal(user_id=actor_id, session_id=uuid4()),
    )
    command = ConnectProviderCommand(
        project_id=disconnected.project_id,
        access_token=SecretStr("new-token"),
        now=datetime.now(UTC),
    )

    result = asyncio.run(
        handler.persist_external(
            command,
            (provider_result, ProviderCredential(access_token="new-token")),
        )
    )

    reconnected = repository.connect_provider.await_args.kwargs["integration"]
    assert result.id == disconnected.id
    assert reconnected.id == disconnected.id
    assert reconnected.connected
    assert reconnected.connected_by == actor_id
    assert repository.connect_provider.await_args.kwargs["credential"] == ProviderCredential(
        access_token="new-token"
    )


def test_connect_provider_accepts_a_verified_github_app_installation():
    actor_id, project_id = uuid4(), uuid4()
    github = AsyncMock()
    github.installation_account.return_value = "example-org"
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration_by_account.return_value = None
    repository.connect_provider.return_value = True
    handler = ConnectProviderHandler(
        repository,
        github,
        AuthenticatedPrincipal(user_id=actor_id, session_id=uuid4()),
    )
    command = ConnectProviderCommand(
        project_id=project_id,
        installation_id=456,
        now=datetime.now(UTC),
    )

    external_call = asyncio.run(handler.prepare_external(command))
    integration, credential = asyncio.run(external_call.execute())
    result = asyncio.run(handler.persist_external(command, (integration, credential)))

    github.installation_account.assert_awaited_once_with(456)
    assert result.account == "example-org"
    assert repository.connect_provider.await_args.kwargs["credential"] == ProviderCredential(
        installation_id=456
    )


def test_connect_provider_requires_exactly_one_valid_credential_mode():
    with pytest.raises(ValueError, match="Exactly one"):
        ConnectProviderCommand(
            project_id=uuid4(),
            now=datetime.now(UTC),
        )
    with pytest.raises(ValueError, match="Exactly one"):
        ConnectProviderCommand(
            project_id=uuid4(),
            access_token=SecretStr("token"),
            installation_id=123,
            now=datetime.now(UTC),
        )


def test_connect_repository_revalidates_connector_and_persists_domain_repository() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration.return_value = integration
    repository.get_repository_by_provider_id.return_value = None
    repository.connect_repository.return_value = True
    handler = ConnectRepositoryHandler(repository, AsyncMock())
    provider_repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )

    result = asyncio.run(
        handler.persist_external(
            ConnectRepositoryCommand(
                project_id=integration.project_id,
                connector_id=integration.id,
                provider_repository_id="123",
            ),
            provider_repository,
        )
    )

    persisted = repository.connect_repository.await_args.args[0]
    assert result.id == provider_repository.id
    assert persisted.project_id == integration.project_id
    assert persisted.integration_id == integration.id
    assert persisted.provider is integration.provider
    repository.get_provider_integration.assert_awaited_once_with(
        project_id=integration.project_id, connector_id=integration.id
    )


def test_connect_repository_rejects_connector_disconnected_before_persistence() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration.return_value = integration.disconnect()
    handler = ConnectRepositoryHandler(repository, AsyncMock())
    provider_repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            handler.persist_external(
                ConnectRepositoryCommand(
                    project_id=integration.project_id,
                    connector_id=integration.id,
                    provider_repository_id="123",
                ),
                provider_repository,
            )
        )

    assert error.value.code == "connector_disconnected"
    repository.connect_repository.assert_not_awaited()


def test_connect_repository_rejects_external_result_outside_requested_scope() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    repository = AsyncMock(spec=IntegrationRepository)
    handler = ConnectRepositoryHandler(repository, AsyncMock())
    provider_repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            handler.persist_external(
                ConnectRepositoryCommand(
                    project_id=uuid4(),
                    connector_id=integration.id,
                    provider_repository_id="123",
                ),
                provider_repository,
            )
        )

    assert error.value.code == "provider_repository_mismatch"
    repository.get_provider_integration.assert_not_awaited()


def test_connect_repository_maps_concurrent_insert_conflict() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_provider_integration.return_value = integration
    repository.get_repository_by_provider_id.return_value = None
    repository.connect_repository.return_value = False
    handler = ConnectRepositoryHandler(repository, AsyncMock())
    provider_repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )

    with pytest.raises(HubApplicationError) as error:
        asyncio.run(
            handler.persist_external(
                ConnectRepositoryCommand(
                    project_id=integration.project_id,
                    connector_id=integration.id,
                    provider_repository_id="123",
                ),
                provider_repository,
            )
        )

    assert error.value.code == "repository_already_connected"


def test_repository_disconnect_revokes_access_but_keeps_domain_identity() -> None:
    integration = ProviderIntegration(uuid4(), uuid4(), Provider.GITHUB, "owner", uuid4())
    repository_state = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )
    repository = AsyncMock(spec=IntegrationRepository)
    repository.get_repository_state.return_value = repository_state
    handler = DisconnectRepositoryHandler(repository)

    result = asyncio.run(
        handler.execute(
            DisconnectRepositoryCommand(
                project_id=integration.project_id, repository_id=repository_state.id
            )
        )
    )

    persisted = repository.save_repository.await_args.args[0]
    assert not persisted.connected
    assert persisted.id == repository_state.id
    repository.revoke_all_repository_access.assert_awaited_once_with(
        project_id=integration.project_id, repository_id=repository_state.id
    )
    assert result.repository_id == repository_state.id
