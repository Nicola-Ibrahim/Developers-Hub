"""Validated immutable values used by platform entities and aggregates."""

from devops_platform.domain.value_objects.application_name import ApplicationName
from devops_platform.domain.value_objects.capacity import Capacity
from devops_platform.domain.value_objects.catalog_identifier import CatalogIdentifier
from devops_platform.domain.value_objects.catalog_version import CatalogVersion
from devops_platform.domain.value_objects.deployment_target import DeploymentTarget
from devops_platform.domain.value_objects.environment_name import EnvironmentName
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.image_digest import ImageDigest
from devops_platform.domain.value_objects.lease import ResourceLease
from devops_platform.domain.value_objects.lease_duration import LeaseDuration
from devops_platform.domain.value_objects.project_identifier import ProjectIdentifier
from devops_platform.domain.value_objects.project_registration import ProjectRegistration
from devops_platform.domain.value_objects.repository_slug import RepositorySlug
from devops_platform.domain.value_objects.resource_endpoint import ResourceEndpoint
from devops_platform.domain.value_objects.resource_name import ResourceName
from devops_platform.domain.value_objects.resource_spec import ResourceSpec
from devops_platform.domain.value_objects.revision import ResourceRevision
from devops_platform.domain.value_objects.statuses import (
    DeletionReason,
    DesiredState,
    ResourceStatus,
)

__all__ = [
    "ApplicationName",
    "Capacity",
    "CatalogIdentifier",
    "CatalogVersion",
    "DeploymentTarget",
    "DeletionReason",
    "DesiredState",
    "EnvironmentName",
    "IdempotencyKey",
    "ImageDigest",
    "LeaseDuration",
    "ProjectIdentifier",
    "ProjectRegistration",
    "RepositorySlug",
    "ResourceEndpoint",
    "ResourceLease",
    "ResourceName",
    "ResourceRevision",
    "ResourceSpec",
    "ResourceStatus",
]
