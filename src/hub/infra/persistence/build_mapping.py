"""Map persisted build rows to and from validated delivery aggregates."""

from hub.domain.delivery.artifact import OciImageArtifact
from hub.domain.delivery.build import Build, BuildExecutionStrategy, BuildStatus
from hub.domain.delivery.source_revision import SourceRevision
from hub.infra.persistence.deployment_mapping import (
    specification_from_data,
    specification_to_data,
)
from hub.infra.persistence.models.build import BuildRow


def build_from_row(row: BuildRow) -> Build:
    artifact = None
    if row.artifact_id is not None:
        if (
            row.artifact_registry is None
            or row.artifact_repository is None
            or row.artifact_digest is None
            or row.artifact_created_at is None
        ):
            raise ValueError("Persisted build artifact fields are incomplete.")
        artifact = OciImageArtifact(
            id=row.artifact_id,
            build_id=row.id,
            project_id=row.project_id,
            repository_id=row.repository_id,
            source_revision=SourceRevision(row.source_commit_sha),
            configuration_digest=row.configuration_digest,
            architecture=row.architecture,
            registry=row.artifact_registry,
            image_repository=row.artifact_repository,
            digest=row.artifact_digest,
            created_at=row.artifact_created_at,
        )
    return Build(
        id=row.id,
        project_id=row.project_id,
        repository_id=row.repository_id,
        target_id=row.target_id,
        execution_strategy=BuildExecutionStrategy(row.execution_strategy),
        external_workflow_run_id=row.external_workflow_run_id,
        external_cancel_confirmed_at=row.external_cancel_confirmed_at,
        source_revision=SourceRevision(row.source_commit_sha),
        configuration_digest=row.configuration_digest,
        architecture=row.architecture,
        dockerfile_path=row.dockerfile_path,
        build_context=row.build_context,
        status=BuildStatus(row.status),
        generation=row.generation,
        version=row.version,
        attempts=row.attempts,
        created_at=row.created_at,
        started_at=row.started_at,
        completed_at=row.completed_at,
        provider_reference=row.provider_reference,
        claim_token=row.claim_token,
        claim_expires_at=row.claim_expires_at,
        artifact=artifact,
        failure_code=row.failure_code,
        service_id=row.service_id,
        service_configuration_revision=row.service_configuration_revision,
        service_configuration=(
            specification_from_data(row.service_configuration)
            if row.service_configuration is not None
            else None
        ),
    )


def build_row_from_state(build: Build) -> BuildRow:
    row = BuildRow(
        id=build.id,
        project_id=build.project_id,
        repository_id=build.repository_id,
        target_id=build.target_id,
        execution_strategy=build.execution_strategy.value,
        external_workflow_run_id=build.external_workflow_run_id,
        external_cancel_confirmed_at=build.external_cancel_confirmed_at,
        source_commit_sha=build.source_revision.commit_sha,
        configuration_digest=build.configuration_digest,
        architecture=build.architecture,
        dockerfile_path=build.dockerfile_path,
        build_context=build.build_context,
        status=build.status.value,
        generation=build.generation,
        version=build.version,
        attempts=build.attempts,
        created_at=build.created_at,
        started_at=build.started_at,
        completed_at=build.completed_at,
        provider_reference=build.provider_reference,
        claim_token=build.claim_token,
        claim_expires_at=build.claim_expires_at,
        failure_code=build.failure_code,
        service_id=build.service_id,
        service_configuration_revision=build.service_configuration_revision,
        service_configuration=(
            specification_to_data(build.service_configuration)
            if build.service_configuration is not None
            else None
        ),
    )
    apply_build_lifecycle(row, build)
    return row


def apply_build_lifecycle(row: BuildRow, build: Build) -> None:
    """Apply mutable aggregate lifecycle fields; accepted source identity stays fixed."""
    artifact = build.artifact
    row.status = build.status.value
    row.generation = build.generation
    row.version = build.version
    row.attempts = build.attempts
    row.started_at = build.started_at
    row.completed_at = build.completed_at
    row.provider_reference = build.provider_reference
    row.claim_token = build.claim_token
    row.claim_expires_at = build.claim_expires_at
    row.execution_strategy = build.execution_strategy.value
    row.external_workflow_run_id = build.external_workflow_run_id
    row.external_cancel_confirmed_at = build.external_cancel_confirmed_at
    row.failure_code = build.failure_code
    row.artifact_id = artifact.id if artifact is not None else None
    row.artifact_registry = artifact.registry if artifact is not None else None
    row.artifact_repository = artifact.image_repository if artifact is not None else None
    row.artifact_digest = artifact.digest if artifact is not None else None
    row.artifact_created_at = artifact.created_at if artifact is not None else None
