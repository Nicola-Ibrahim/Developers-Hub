"""Publish the selected blueprint as a customer-reviewed GitHub pull request."""

import hashlib
from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from hub.application.integrations.repository_provider_access import (
    get_repository_provider_access,
)
from hub.application.interfaces.delivery import GitHubPullRequest
from hub.application.interfaces.integrations import (
    GitHubProvider,
    IntegrationRepository,
    SourceArchiveContent,
)
from hub.application.interfaces.onboarding import ProjectOnboardingRepository
from hub.application.interfaces.projects import ProjectRepository
from hub.application.interfaces.services import ServiceRepository
from hub.application.shared.errors import HubApplicationError
from hub.application.shared.external_execution import ExternalCall
from hub.domain.errors import DomainError
from hub.domain.infrastructure.hosting_configuration import render_fastapi_vps_postgresql
from hub.domain.integrations.integration import Provider
from hub.domain.integrations.repository import Repository
from hub.domain.onboarding.project_onboarding import (
    ProjectOnboarding,
    ProjectOnboardingStage,
)
from hub.domain.projects.project import Project
from hub.domain.services.service import Service
from shared.mediator import AuthorizationMetadata, Command, external_command_handler


class ProposeHostingConfigurationResult(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    project_id: UUID
    stage: ProjectOnboardingStage
    revision: int
    pull_request_number: int
    branch: str
    pull_request_url: str
    head_commit_sha: str


class ProposeHostingConfigurationCommand(BaseModel, Command[ProposeHostingConfigurationResult]):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    authorization: ClassVar[AuthorizationMetadata] = AuthorizationMetadata(
        action="onboarding.configuration.publish", resource="project_onboarding"
    )

    project_id: UUID


@dataclass(frozen=True, slots=True)
class _ConfigurationPublication:
    onboarding_revision: int
    service_configuration_revision: int
    branch: str
    pull_request: GitHubPullRequest


@external_command_handler(ProposeHostingConfigurationCommand, persists_result=True)
class ProposeHostingConfigurationHandler:
    def __init__(
        self,
        onboardings: ProjectOnboardingRepository,
        projects: ProjectRepository,
        services: ServiceRepository,
        integrations: IntegrationRepository,
        github: GitHubProvider,
    ) -> None:
        self._onboardings = onboardings
        self._projects = projects
        self._services = services
        self._integrations = integrations
        self._github = github

    async def prepare_external(
        self, command: ProposeHostingConfigurationCommand
    ) -> ExternalCall[_ConfigurationPublication]:
        onboarding, project, service, repository = await self._load_selection(command.project_id)
        if onboarding.blueprint is None or onboarding.parameters is None:
            raise self._blueprint_required()
        if repository.provider is not Provider.GITHUB:
            raise HubApplicationError(
                "github_repository_required",
                "The selected hosting blueprint currently requires a GitHub repository",
                kind="invalid",
            )
        files = _render_files(service, onboarding)
        branch = _configuration_branch(files)
        if (
            onboarding.stage is ProjectOnboardingStage.CONFIGURATION_PROPOSED
            and onboarding.configuration_branch != branch
        ):
            raise HubApplicationError(
                "configuration_proposal_pending",
                "The service configuration changed while a pull request is pending",
                kind="conflict",
            )
        access = await get_repository_provider_access(
            self._integrations,
            project_id=project.id,
            repository_id=repository.id,
        )
        github = self._github
        default_branch = repository.default_branch
        title = f"Add {service.specification.service_name} hosting configuration"
        body = (
            f"This pull request proposes the reviewed {onboarding.blueprint.id} "
            f"blueprint version {onboarding.blueprint.version}.\n\n"
            "Review the generated files and merge this pull request to continue onboarding. "
            "No existing files were modified, and no credentials are included."
        )

        async def publish() -> _ConfigurationPublication:
            pull_request = await github.create_configuration_pull_request(
                access.credential,
                repository=access.slug,
                default_branch=default_branch,
                branch=branch,
                title=title,
                body=body,
                files=files,
            )
            if pull_request.head_branch != branch:
                raise HubApplicationError(
                    "provider_repository_mismatch",
                    "GitHub returned a pull request for a different configuration branch",
                    kind="conflict",
                )
            return _ConfigurationPublication(
                onboarding_revision=onboarding.revision,
                service_configuration_revision=service.configuration_revision,
                branch=branch,
                pull_request=pull_request,
            )

        return ExternalCall(publish)

    async def persist_external(
        self,
        command: ProposeHostingConfigurationCommand,
        publication: _ConfigurationPublication,
    ) -> ProposeHostingConfigurationResult:
        onboarding = await self._onboardings.get_for_update(project_id=command.project_id)
        if onboarding is None:
            raise HubApplicationError(
                "project_onboarding_not_found", "Project onboarding was not found", kind="not_found"
            )
        if onboarding.revision != publication.onboarding_revision:
            raise HubApplicationError(
                "project_onboarding_conflict",
                "Project onboarding changed while configuration was published",
                kind="conflict",
            )
        service_id = onboarding.parameters.service_id if onboarding.parameters is not None else None
        service = (
            None
            if service_id is None
            else await self._services.get(project_id=command.project_id, service_id=service_id)
        )
        if (
            service is None
            or service.configuration_revision != publication.service_configuration_revision
            or _configuration_branch(_render_files(service, onboarding)) != publication.branch
            or publication.pull_request.head_branch != publication.branch
        ):
            raise HubApplicationError(
                "project_configuration_conflict",
                "Service configuration changed while the pull request was published",
                kind="conflict",
            )
        pull_request = publication.pull_request
        try:
            updated = onboarding.propose_configuration(
                pull_request_number=pull_request.number,
                branch=publication.branch,
                pull_request_url=pull_request.web_url,
                head_commit_sha=pull_request.head_commit_sha,
            )
        except DomainError as error:
            raise HubApplicationError(
                "configuration_proposal_conflict",
                "A different configuration proposal is already recorded",
                kind="conflict",
            ) from error
        if updated != onboarding and not await self._onboardings.save(
            updated, expected_revision=onboarding.revision
        ):
            raise HubApplicationError(
                "project_onboarding_conflict",
                "Project onboarding changed concurrently",
                kind="conflict",
            )
        return ProposeHostingConfigurationResult(
            project_id=updated.project_id,
            stage=updated.stage,
            revision=updated.revision,
            pull_request_number=pull_request.number,
            branch=publication.branch,
            pull_request_url=pull_request.web_url,
            head_commit_sha=pull_request.head_commit_sha,
        )

    async def _load_selection(
        self, project_id: UUID
    ) -> tuple[ProjectOnboarding, Project, Service, Repository]:
        onboarding = await self._onboardings.get(project_id=project_id)
        if onboarding is None:
            raise HubApplicationError(
                "project_onboarding_not_found", "Project onboarding was not found", kind="not_found"
            )
        if onboarding.parameters is None:
            raise self._blueprint_required()
        project = await self._projects.get(project_id)
        if project is None:
            raise HubApplicationError("project_not_found", "Project not found", kind="not_found")
        service = await self._services.get(
            project_id=project.id, service_id=onboarding.parameters.service_id
        )
        if service is None:
            raise HubApplicationError("service_not_found", "Service not found", kind="not_found")
        repository = await self._integrations.get_repository_state(
            project_id=project.id, repository_id=service.source_repository_id
        )
        if repository is None or not repository.connected:
            raise HubApplicationError(
                "repository_not_found",
                "Connected service repository was not found",
                kind="not_found",
            )
        return onboarding, project, service, repository

    @staticmethod
    def _blueprint_required() -> HubApplicationError:
        return HubApplicationError(
            "hosting_blueprint_required",
            "Select a hosting blueprint before publishing configuration",
            kind="invalid",
        )


def _render_files(
    service: Service, onboarding: ProjectOnboarding
) -> tuple[SourceArchiveContent, ...]:
    if onboarding.parameters is None:
        raise ProposeHostingConfigurationHandler._blueprint_required()
    return tuple(
        SourceArchiveContent(path=item.path, content=item.content.encode("utf-8"))
        for item in render_fastapi_vps_postgresql(service=service, parameters=onboarding.parameters)
    )


def _configuration_branch(files: tuple[SourceArchiveContent, ...]) -> str:
    digest = hashlib.sha256()
    for item in sorted(files, key=lambda source_file: source_file.path):
        digest.update(item.path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.content)
        digest.update(b"\0")
    return f"developers-hub/config-{digest.hexdigest()[:24]}"
