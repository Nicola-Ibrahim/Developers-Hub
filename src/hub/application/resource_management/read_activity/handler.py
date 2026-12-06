from hub.application.interfaces.resources import (
    ResourceActivity,
    ResourceRepository,
)
from hub.application.resource_management.read_activity.query import (
    ListResourceActivityQuery,
)
from shared.mediator import QueryHandler


class ListResourceActivityQueryHandler(QueryHandler[ListResourceActivityQuery]):
    def __init__(self, repository: ResourceRepository) -> None:
        self.repository = repository

    async def execute(self, query: ListResourceActivityQuery) -> tuple[ResourceActivity, ...]:
        assert query.project_id is not None
        return await self.repository.activity(
            query.project_id,
            query.limit + 1,
            after=query.after,
            event_type=query.event_type,
            since=query.since,
            until=query.until,
        )
