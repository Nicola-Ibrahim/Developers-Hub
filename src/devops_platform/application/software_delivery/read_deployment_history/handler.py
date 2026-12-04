from devops_platform.application.interfaces.applications import (
    ApplicationReadRepository,
)
from devops_platform.application.shared.dto import require_resolved_access
from devops_platform.application.shared.errors import PlatformRequestError
from devops_platform.application.software_delivery.read_deployment_history.query import (
    ReadDeploymentHistory,
)
from devops_platform.application.software_delivery.shared.models import DeploymentDetails
from shared.mediator import QueryHandler


class ReadDeploymentHistoryHandler(QueryHandler[ReadDeploymentHistory]):
    def __init__(self, repository: ApplicationReadRepository) -> None:
        self.repository = repository

    async def execute(self, query: ReadDeploymentHistory) -> tuple[DeploymentDetails, ...]:
        project_id = require_resolved_access(query.access).project_id
        if await self.repository.find_application(project_id, query.application_id) is None:
            raise PlatformRequestError("workload_not_found", "Application was not found", 404)
        return await self.repository.deployment_history(
            project_id,
            query.application_id,
            limit=query.limit + 1,
            after=query.after,
            status=query.status,
        )
