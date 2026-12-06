from hub.application.applications.get_application.query import ReadApplication
from hub.application.interfaces.applications import (
    ApplicationReadRepository,
)
from hub.application.shared.dto import require_resolved_access
from hub.application.shared.errors import PlatformRequestError
from hub.application.software_delivery.shared.models import (
    ApplicationDetails,
    DeliveryStepDetails,
)
from shared.mediator import QueryHandler


class ReadApplicationHandler(QueryHandler[ReadApplication]):
    def __init__(self, repository: ApplicationReadRepository) -> None:
        self.repository = repository

    async def execute(
        self, query: ReadApplication
    ) -> tuple[ApplicationDetails, tuple[DeliveryStepDetails, ...]]:
        application = await self.repository.find_application(
            require_resolved_access(query.access).project_id, query.application_id
        )
        if application is None:
            raise PlatformRequestError("workload_not_found", "Application was not found", 404)
        return application, await self.repository.list_steps(application.id)
