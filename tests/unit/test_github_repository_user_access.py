import asyncio
from unittest.mock import AsyncMock

import pytest

from hub.application.interfaces.source_control import GitHubInstallation
from hub.infra.source_control.github.adapter import GitHubAdapter


@pytest.mark.parametrize("permission", ["write", "maintain", "admin"])
def test_authorizing_github_user_requires_repository_write_permission(permission: str):
    github = GitHubAdapter()
    github._authorization.client.request = AsyncMock(return_value={"permission": permission})

    allowed = asyncio.run(
        github.has_repository_write_access(
            GitHubInstallation(installation_id=123), "owner/repo", "octocat"
        )
    )

    assert allowed is True
    github._authorization.client.request.assert_awaited_once_with(
        GitHubInstallation(installation_id=123),
        "GET",
        "/repos/owner/repo/collaborators/octocat/permission",
    )


@pytest.mark.parametrize("permission", ["read", "triage", "none", None])
def test_authorizing_github_user_without_write_permission_is_rejected(permission: str | None):
    github = GitHubAdapter()
    github._authorization.client.request = AsyncMock(return_value={"permission": permission})

    allowed = asyncio.run(
        github.has_repository_write_access(
            GitHubInstallation(installation_id=123), "owner/repo", "octocat"
        )
    )

    assert allowed is False


def test_invalid_repository_and_user_fail_closed():
    github = GitHubAdapter()
    github._authorization.client.request = AsyncMock(return_value={"permission": "admin"})

    allowed = asyncio.run(
        github.has_repository_write_access(GitHubInstallation(installation_id=123), "../repo", "")
    )

    assert allowed is False
    github._authorization.client.request.assert_not_awaited()
