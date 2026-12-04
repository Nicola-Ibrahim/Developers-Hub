"""Queue an approved immutable image for application deployment."""

from devops_platform.application.interfaces.software_delivery import (
    ApplicationDeploymentRepository,
    ApprovedImageCatalog,
    RequestFingerprint,
)
from devops_platform.application.shared.dto import require_resolved_access
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.deploy_application.command import (
    DeployApplication,
)
from devops_platform.application.software_delivery.shared.models import DeploymentDetails
from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.deployment_target import DeploymentTarget
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.image_digest import ImageDigest
from shared.mediator import CommandHandler


class DeployApplicationHandler(CommandHandler[DeployApplication]):
    def __init__(
        self,
        repository: ApplicationDeploymentRepository,
        images: ApprovedImageCatalog,
        fingerprint: RequestFingerprint,
    ) -> None:
        self.repository, self.images = repository, images
        self.fingerprint = fingerprint

    async def execute(self, message: DeployApplication) -> DeploymentDetails:
        access, application_id, command = (
            require_resolved_access(message.access),
            message.application_id,
            message.request,
        )
        try:
            IdempotencyKey(message.idempotency_key)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_idempotency_key", "Idempotency-Key is invalid", 422
            ) from error
        try:
            image = ImageDigest(command.image_digest)
        except DomainError as error:
            raise PlatformRequestError(
                "immutable_image_required",
                "Deployment requires an image pinned by SHA-256 digest",
                422,
            ) from error
        try:
            target = DeploymentTarget(command.target_id)
        except DomainError as error:
            if image.is_local_image_id and command.target_id != "local":
                raise PlatformRequestError(
                    "immutable_image_required",
                    "Bare Docker image IDs are supported only for the local target",
                    422,
                ) from error
            raise PlatformRequestError(
                "invalid_target", "Deployment target is invalid", 422
            ) from error
        try:
            approved_for_target = self.images.is_approved(command.image_digest, command.target_id)
            target.require_approved_image(image, approved=approved_for_target)
        except DomainError as error:
            if image.is_local_image_id and target.value != "local":
                raise PlatformRequestError(
                    "immutable_image_required",
                    "Bare Docker image IDs are supported only for the local target",
                    422,
                ) from error
            raise PlatformRequestError(
                "image_not_approved", "Image is not approved for this target", 403
            ) from error
        return await self.repository.enqueue_deployment(
            access,
            application_id,
            command,
            message.idempotency_key,
            self.fingerprint.for_value(command),
            message.now,
        )
