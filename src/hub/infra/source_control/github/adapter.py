"""Application-facing GitHub adapter composed from one shared transport."""

from __future__ import annotations

from uuid import UUID

from hub.application.interfaces.delivery import (
    GitHubBranch,
    GitHubCommit,
    GitHubDeployment,
    GitHubPullRequest,
    GitHubPullRequestReviewStatus,
    GitHubSourceArchive,
    GitHubWorkflow,
    GitHubWorkflowRun,
)
from hub.application.interfaces.source_control import (
    GitHubAuthorizedUser,
    GitHubDeploymentEnvironment,
    GitHubInstallation,
    GitHubInstallationAccount,
    GitHubRepository,
    SourceArchiveContent,
)
from hub.domain.delivery.source_revision import SourceRevision
from hub.infra.source_control.github.authorization import GitHubAuthorizationOperations
from hub.infra.source_control.github.client import GitHubTransport
from hub.infra.source_control.github.configuration import GitHubConfigurationOperations
from hub.infra.source_control.github.delivery import GitHubDeliveryOperations
from hub.infra.source_control.github.repositories import GitHubRepositoryOperations
from hub.infra.source_control.github.source import GitHubSourceOperations


class GitHubAdapter(GitHubTransport):
    """Compose source, repository, and delivery operations over one token cache/transport."""

    def __init__(
        self,
        api_url: str = "https://api.github.com",
        *,
        app_id: str | None = None,
        app_private_key: str | None = None,
        oauth_client_id: str | None = None,
        oauth_client_secret: str | None = None,
        oauth_callback_url: str | None = None,
    ) -> None:
        super().__init__(
            api_url,
            app_id=app_id,
            app_private_key=app_private_key,
            oauth_client_id=oauth_client_id,
            oauth_client_secret=oauth_client_secret,
            oauth_callback_url=oauth_callback_url,
        )
        self._authorization = GitHubAuthorizationOperations(self)
        self._repositories = GitHubRepositoryOperations(self, self._authorization)
        self._source = GitHubSourceOperations(self)
        self._configuration = GitHubConfigurationOperations(self)
        self._delivery = GitHubDeliveryOperations(self)

    async def verify_installation(
        self: GitHubAdapter, installation_id: int
    ) -> GitHubInstallationAccount:
        return await self._authorization.verify_installation(installation_id)

    async def verify_authorized_installation(
        self: GitHubAdapter, *, code: str, verifier: str, installation_id: int
    ) -> GitHubAuthorizedUser | None:
        return await self._authorization.verify_authorized_installation(
            code=code, verifier=verifier, installation_id=installation_id
        )

    async def has_repository_write_access(
        self: GitHubAdapter, installation: GitHubInstallation, repository: str, username: str
    ) -> bool:
        return await self._authorization.has_repository_write_access(
            installation, repository, username
        )

    async def list_repositories(
        self: GitHubAdapter, installation: GitHubInstallation
    ) -> tuple[GitHubRepository, ...]:
        return await self._repositories.list_repositories(installation)

    async def create_private_repository(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        account: str,
        name: str,
        description: str | None,
    ) -> GitHubRepository:
        return await self._repositories.create_private_repository(
            credential, account, name, description
        )

    async def import_private_repository(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        *,
        account: str,
        name: str,
        description: str | None,
        import_id: UUID,
        archive_sha256: str,
        files: tuple[SourceArchiveContent, ...],
    ) -> GitHubRepository:
        return await self._repositories.import_private_repository(
            credential,
            account=account,
            name=name,
            description=description,
            import_id=import_id,
            archive_sha256=archive_sha256,
            files=files,
        )

    async def create_configuration_pull_request(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        *,
        repository: str,
        default_branch: str,
        branch: str,
        title: str,
        body: str,
        files: tuple[SourceArchiveContent, ...],
    ) -> GitHubPullRequest:
        return await self._configuration.create_configuration_pull_request(
            credential,
            repository=repository,
            default_branch=default_branch,
            branch=branch,
            title=title,
            body=body,
            files=files,
        )

    async def list_branches(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str
    ) -> tuple[GitHubBranch, ...]:
        return await self._delivery.list_branches(credential, repository)

    async def list_pull_requests(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, state: str = "open"
    ) -> tuple[GitHubPullRequest, ...]:
        return await self._delivery.list_pull_requests(credential, repository, state)

    async def get_pull_request(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, number: int
    ) -> GitHubPullRequest:
        return await self._delivery.get_pull_request(credential, repository, number)

    async def get_pull_request_review_status(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, number: int
    ) -> GitHubPullRequestReviewStatus:
        return await self._delivery.get_pull_request_review_status(credential, repository, number)

    async def resolve_commit(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, ref: str
    ) -> GitHubCommit:
        return await self._source.resolve_commit(credential, repository, ref)

    async def list_workflows(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str
    ) -> tuple[GitHubWorkflow, ...]:
        return await self._delivery.list_workflows(credential, repository)

    async def list_workflow_runs(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        repository: str,
        workflow_id: str | None,
    ) -> tuple[GitHubWorkflowRun, ...]:
        return await self._delivery.list_workflow_runs(credential, repository, workflow_id)

    async def get_workflow_run(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, run_id: str
    ) -> GitHubWorkflowRun:
        return await self._delivery.get_workflow_run(credential, repository, run_id)

    async def get_workflow_logs(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, run_id: str
    ) -> tuple[tuple[str, str], ...]:
        return await self._delivery.get_workflow_logs(credential, repository, run_id)

    async def trigger_workflow(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        repository: str,
        workflow_id: str,
        branch: str,
        inputs: dict[str, str],
    ) -> None:
        return await self._delivery.trigger_workflow(
            credential, repository, workflow_id, branch, inputs
        )

    async def retry_workflow(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, run_id: str
    ) -> None:
        return await self._delivery.retry_workflow(credential, repository, run_id)

    async def cancel_workflow(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, run_id: str
    ) -> None:
        return await self._delivery.cancel_workflow(credential, repository, run_id)

    async def configure_deployment_environment(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        repository: str,
        environment: GitHubDeploymentEnvironment,
    ) -> None:
        return await self._delivery.configure_deployment_environment(
            credential, repository, environment
        )

    async def delete_deployment_environment_secret(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        repository: str,
        environment: str,
        secret_name: str,
    ) -> None:
        return await self._delivery.delete_deployment_environment_secret(
            credential, repository, environment, secret_name
        )

    async def list_deployments(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str
    ) -> tuple[GitHubDeployment, ...]:
        return await self._delivery.list_deployments(credential, repository)

    async def get_deployment(
        self: GitHubAdapter, credential: GitHubInstallation, repository: str, deployment_id: str
    ) -> GitHubDeployment:
        return await self._delivery.get_deployment(credential, repository, deployment_id)

    async def get_source_archive(
        self: GitHubAdapter,
        credential: GitHubInstallation,
        repository: str,
        revision: SourceRevision,
    ) -> GitHubSourceArchive:
        return await self._source.get_source_archive(credential, repository, revision)
