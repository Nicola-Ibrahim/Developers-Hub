from devops_platform.application.interfaces.resources import (
    ResourceActivity,
    ResourceRepository,
)
from devops_platform.application.resource_management.read_activity.query import (
    ReadResourceActivity,
)
from shared.mediator import QueryHandler


class ListResourceActivityQueryHandler(QueryHandler[ReadResourceActivity]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: ReadResourceActivity) -> tuple[ResourceActivity, ...]:
        return await self.repository.activity(
            query.project_id,
            query.limit + 1,
            after=query.after,
            event_type=query.event_type,
            since=query.since,
            until=query.until,
        )
