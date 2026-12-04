"""Approved deployment target identifier and image compatibility rules."""

from dataclasses import dataclass

from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.catalog_identifier import CatalogIdentifier
from devops_platform.domain.value_objects.image_digest import ImageDigest


@dataclass(frozen=True, slots=True)
class DeploymentTarget:
    value: str

    def __post_init__(self) -> None:
        try:
            CatalogIdentifier(self.value)
        except DomainError as error:
            raise DomainError("Deployment target is invalid.") from error

    def require_approved_image(self, image: ImageDigest, *, approved: bool) -> None:
        if image.is_local_image_id and self.value != "local":
            raise DomainError("Bare Docker image IDs are supported only for the local target.")
        if not approved:
            raise DomainError("Image is not approved for this target.")
