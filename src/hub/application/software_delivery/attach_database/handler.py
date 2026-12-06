"""Request a database attachment for a registered application."""

from hub.application.interfaces.software_delivery import (
    ApplicationResourceAttachmentRepository,
    RequestFingerprint,
)
from hub.application.shared.dto import require_resolved_access
from hub.application.shared.errors import PlatformRequestError
from hub.application.software_delivery.attach_database.command import (
    AttachDatabase,
)
from hub.application.software_delivery.shared.models import DeliveryStepDetails
from hub.domain.errors import DomainError
from hub.domain.resource_management.catalog_identifier import CatalogIdentifier
from hub.domain.resource_management.catalog_version import CatalogVersion
from hub.domain.resource_management.lease_duration import LeaseDuration
from hub.domain.software_delivery.idempotency_key import IdempotencyKey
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
