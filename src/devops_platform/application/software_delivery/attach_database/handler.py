"""Request a database attachment for a registered application."""

from devops_platform.application.interfaces.software_delivery import (
    ApplicationResourceAttachmentRepository,
    RequestFingerprint,
)
from devops_platform.application.shared.dto import require_resolved_access
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.attach_database.command import (
    AttachDatabase,
)
from devops_platform.application.software_delivery.shared.models import DeliveryStepDetails
from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.catalog_identifier import CatalogIdentifier
from devops_platform.domain.value_objects.catalog_version import CatalogVersion
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.lease_duration import LeaseDuration
from shared.mediator import CommandHandler


class AttachApplicationResourceHandler(CommandHandler[AttachDatabase]):
    def __init__(
        self,
        repository: ApplicationResourceAttachmentRepository,
        fingerprint: RequestFingerprint,
    ) -> None:
        self.repository, self.fingerprint = repository, fingerprint

    async def execute(self, message: AttachDatabase) -> DeliveryStepDetails:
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
            CatalogIdentifier(command.template_id)
            CatalogVersion(command.version)
            CatalogIdentifier(command.target_id)
            CatalogIdentifier(command.size_id)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_resource", "Resource request is invalid", 422
            ) from error
        try:
            LeaseDuration(command.ttl_seconds)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_lease", "Resource lifetime is outside policy", 422
            ) from error
        return await self.repository.enqueue_resource_attachment(
            access,
            application_id,
            command,
            message.idempotency_key,
            self.fingerprint.for_value(command),
            message.now,
        )
