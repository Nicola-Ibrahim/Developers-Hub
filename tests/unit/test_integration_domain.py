from uuid import uuid4

import pytest

from hub.domain.errors import DomainError
from hub.domain.projects.membership import ProjectMembership, ProjectRole
from hub.domain.source_control.connection import SourceControlConnection, SourceControlProvider
from hub.domain.source_control.repository import ConnectedRepository, RepositorySlug
from hub.domain.source_control.repository_access import RepositoryRole


def test_provider_integration_derives_repository_ownership_and_provider() -> None:
    integration = SourceControlConnection(
        id=uuid4(),
        project_id=uuid4(),
        provider=SourceControlProvider.GITHUB,
        account_login="developers-hub",
        connected_by=uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )

    repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="1234",
        slug="Developers-Hub/api",
        web_url="https://github.com/Developers-Hub/api",
        default_branch="main",
    )

    assert repository.project_id == integration.project_id
    assert repository.connection_id == integration.id
    assert repository.provider is integration.provider
    assert repository.slug == RepositorySlug("developers-hub/api")


def test_disconnected_provider_retains_identity_but_cannot_connect_repositories() -> None:
    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )
    disconnected = integration.disconnect()

    assert disconnected.id == integration.id
    assert disconnected.project_id == integration.project_id
    assert not disconnected.connected
    assert disconnected.installation_id is None
    assert disconnected.account_id == integration.account_id
    assert disconnected.disconnect() is disconnected
    reconnected = disconnected.reconnect(
        connected_by=uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
        account_login="renamed-owner",
    )
    assert reconnected.connected
    assert reconnected.account_login == "renamed-owner"
    assert reconnected.account_id == integration.account_id

    with pytest.raises(DomainError, match="disconnected provider"):
        disconnected.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="1",
            slug="owner/repo",
            web_url="https://github.com/owner/repo",
            default_branch="main",
        )


def test_repository_rejects_non_https_or_mismatched_github_url() -> None:
    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )

    with pytest.raises(DomainError, match="HTTPS"):
        integration.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="1",
            slug="owner/repo",
            web_url="http://github.com/owner/repo",
            default_branch="main",
        )


@pytest.mark.parametrize(
    "web_url",
    (
        "https://github.com:invalid/owner/repo",
        "https://[broken/owner/repo",
    ),
)
def test_repository_translates_malformed_url_authority_to_domain_error(web_url: str) -> None:
    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )

    with pytest.raises(DomainError, match="HTTPS"):
        integration.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="1",
            slug="owner/repo",
            web_url=web_url,
            default_branch="main",
        )


def test_integration_domain_rejects_malformed_runtime_values() -> None:
    with pytest.raises(DomainError):
        RepositorySlug(None)  # type: ignore[arg-type]
    with pytest.raises(DomainError):
        SourceControlConnection(
            uuid4(),
            uuid4(),
            SourceControlProvider.GITHUB,
            None,
            uuid4(),
            installation_id=456,
            account_id=789,
            github_user_id=987654,
            github_user_login="octocat",
        )  # type: ignore[arg-type]

    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )
    with pytest.raises(DomainError, match="HTTPS"):
        integration.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="1",
            slug="owner/repo",
            web_url=None,  # type: ignore[arg-type]
            default_branch="main",
        )

    with pytest.raises(DomainError, match="slug"):
        integration.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="1",
            slug="owner/repo",
            web_url="https://github.com/owner/other",
            default_branch="main",
        )


def test_repository_access_requires_membership_in_its_project() -> None:
    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )
    repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="1",
        slug="owner/repo",
        web_url="https://github.com/owner/repo",
        default_branch="main",
    )
    membership = ProjectMembership(uuid4(), uuid4(), ProjectRole.DEVELOPER)

    with pytest.raises(DomainError, match="owning project"):
        repository.grant_access(membership=membership, role=RepositoryRole.EDITOR)

    matching_membership = ProjectMembership(
        membership.user_id, integration.project_id, ProjectRole.DEVELOPER
    )
    access = repository.grant_access(membership=matching_membership, role=RepositoryRole.VIEWER)
    assert access.repository_id == repository.id
    assert access.user_id == membership.user_id
    assert access.role is RepositoryRole.VIEWER


def test_repository_access_rejects_malformed_membership_and_repository_identity() -> None:
    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )
    with pytest.raises(DomainError, match="slug"):
        ConnectedRepository(
            id=uuid4(),
            project_id=integration.project_id,
            connection_id=integration.id,
            provider=integration.provider,
            provider_repository_id="1",
            slug=None,  # type: ignore[arg-type]
            web_url="https://github.com/owner/repo",
            default_branch="main",
        )
    with pytest.raises(DomainError, match="SourceControlProvider repository identity"):
        integration.connect_repository(
            repository_id=uuid4(),
            provider_repository_id="123\n456",
            slug="owner/repo",
            web_url="https://github.com/owner/repo",
            default_branch="main",
        )
    repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="1",
        slug="owner/repo",
        web_url="https://github.com/owner/repo",
        default_branch="main",
    )
    with pytest.raises(DomainError, match="valid project membership"):
        repository.grant_access(
            membership=object(),  # type: ignore[arg-type]
            role=RepositoryRole.EDITOR,
        )


def test_repository_disconnect_retains_identity_and_reconnect_requires_same_owner() -> None:
    integration = SourceControlConnection(
        uuid4(),
        uuid4(),
        SourceControlProvider.GITHUB,
        "owner",
        uuid4(),
        installation_id=456,
        account_id=789,
        github_user_id=987654,
        github_user_login="octocat",
    )
    repository = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="owner/repository",
        web_url="https://github.com/owner/repository",
        default_branch="main",
    )
    disconnected = repository.disconnect()

    assert not disconnected.connected
    assert disconnected.disconnect() is disconnected
    with pytest.raises(DomainError, match="disconnected repository"):
        disconnected.grant_access(
            membership=ProjectMembership(uuid4(), integration.project_id, ProjectRole.DEVELOPER),
            role=RepositoryRole.EDITOR,
        )

    refreshed_provider_state = integration.connect_repository(
        repository_id=uuid4(),
        provider_repository_id="123",
        slug="Owner/ConnectedRepository",
        web_url="https://github.com/Owner/ConnectedRepository",
        default_branch="trunk",
    )
    reconnected = disconnected.reconnect(refreshed_provider_state)
    assert reconnected.connected
    assert reconnected.id == repository.id
    assert reconnected.default_branch == "trunk"
    with pytest.raises(DomainError, match="ownership"):
        disconnected.reconnect(
            SourceControlConnection(
                uuid4(),
                integration.project_id,
                SourceControlProvider.GITHUB,
                "other",
                uuid4(),
                installation_id=456,
                account_id=789,
                github_user_id=987654,
                github_user_login="octocat",
            ).connect_repository(
                repository_id=uuid4(),
                provider_repository_id="123",
                slug="owner/repository",
                web_url="https://github.com/owner/repository",
                default_branch="main",
            )
        )
