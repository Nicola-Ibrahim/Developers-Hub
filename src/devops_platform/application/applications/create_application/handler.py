"""Register a generated application from an approved template."""

from devops_platform.application.applications.create_application.command import (
    CreateApplication,
)
from devops_platform.application.interfaces.applications import (
    ApplicationCreationRepository,
)
from devops_platform.application.interfaces.software_delivery import (
    ApplicationDeliveryFailure,
    RequestFingerprint,
    TemplateCatalog,
)
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.shared.models import WorkloadDetails


class CreateApplicationHandler:
    def __init__(
        self,
        repository: ApplicationCreationRepository,
        templates: TemplateCatalog,
        fingerprint: RequestFingerprint,
    ) -> None:
        self.repository, self.templates = repository, templates
        self.fingerprint = fingerprint

    async def execute(self, message: CreateApplication) -> tuple[WorkloadDetails, bool]:
        access, request = message.access, message.request
        try:
            self.templates.get(request.template_id, request.template_version)
        except ApplicationDeliveryFailure as error:
            if error.code == "template_not_found":
                raise PlatformRequestError(
                    error.code, "Application template was not found", 404
                ) from error
            raise
        return await self.repository.create_application(
            access,
            request,
            message.idempotency_key,
            self.fingerprint.for_value(request),
            message.now,
        )
