from hub.application.interfaces.software_delivery import (
    LocalPreviewRepository,
    RequestFingerprint,
)
from hub.application.shared.errors import PlatformRequestError
from hub.application.software_delivery.create_local_preview.command import (
    CreateLocalPreview,
)
from hub.application.software_delivery.shared.models import WorkloadDetails
from hub.domain.errors import DomainError
from hub.domain.resource_management.lease_duration import LeaseDuration
from hub.domain.software_delivery.application_name import ApplicationName
from hub.domain.software_delivery.idempotency_key import IdempotencyKey
from shared.mediator import CommandHandler


class CreateLocalPreviewHandler(CommandHandler[CreateLocalPreview]):
    def __init__(
        self,
        repository: LocalPreviewRepository,
        fingerprint: RequestFingerprint,
    ) -> None:
        self.repository = repository
        self.fingerprint = fingerprint

    async def execute(self, message: CreateLocalPreview) -> tuple[WorkloadDetails, bool]:
        request = message.request
        try:
            IdempotencyKey(message.idempotency_key)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_idempotency_key", "Idempotency-Key is invalid", 422
            ) from error
        try:
            ApplicationName(request.name)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_workload_name", "Workload name is invalid", 422
            ) from error
        try:
            LeaseDuration(request.ttl_seconds)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_lease", "Preview lifetime is outside policy", 422
            ) from error
        return await self.repository.create_local_preview(
            message.access,
            request,
            message.idempotency_key,
            self.fingerprint.for_value(request),
            message.now,
        )
