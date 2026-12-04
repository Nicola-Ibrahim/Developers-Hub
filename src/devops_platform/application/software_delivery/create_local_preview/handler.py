from devops_platform.application.interfaces.software_delivery import (
    LocalPreviewRepository,
    RequestFingerprint,
)
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.create_local_preview.command import (
    CreateLocalPreview,
)
from devops_platform.application.software_delivery.shared.models import WorkloadDetails
from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.application_name import ApplicationName
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.lease_duration import LeaseDuration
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
