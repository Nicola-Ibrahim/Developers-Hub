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
from devops_platform.domain.errors import DomainError
from devops_platform.domain.value_objects.application_name import ApplicationName
from devops_platform.domain.value_objects.catalog_identifier import CatalogIdentifier
from devops_platform.domain.value_objects.idempotency_key import IdempotencyKey
from devops_platform.domain.value_objects.template_version import TemplateVersion
from shared.mediator import CommandHandler


class CreateApplicationHandler(CommandHandler[CreateApplication]):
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
            CatalogIdentifier(request.template_id)
            TemplateVersion(request.template_version)
        except DomainError as error:
            raise PlatformRequestError(
                "invalid_template", "Template identifier or version is invalid", 422
            ) from error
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
