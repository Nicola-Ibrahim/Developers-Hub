import asyncio

from dishka import Scope

from api.composition import make_api_container
from backend_settings import BackendSettings
from hub.application.resource_management.list_resources.handler import ReadResourcesHandler
from hub.application.resource_management.submit_database_request.handler import (  # noqa: E501
    RequestTemporaryDatabaseHandler,
)
from shared.db.settings import DatabaseSettings
from shared.db.unit_of_work import SqlAlchemyUnitOfWork


def test_platform_di_binds_both_context_repositories_to_one_operation_session():
    backend_settings = BackendSettings(token_pepper="p" * 40)
    database_settings = DatabaseSettings(
        database_url="postgresql+psycopg://localhost:1/devops_hub_test"
    )
    container = make_api_container(backend_settings, database_settings)

    async def run():
        try:
            async with container() as scope:
                snapshots = []
                for _ in range(2):
                    async with scope(scope=Scope.ACTION) as action_scope:
                        request = await action_scope.get(RequestTemporaryDatabaseHandler)
                        read = await action_scope.get(ReadResourcesHandler)
                        unit = await action_scope.get(SqlAlchemyUnitOfWork)
                        assert request.repository._session is read.repository._session
                        assert read.repository._session is unit.session
                        snapshots.append((request.repository, read.repository, unit.session))
                        await unit.session.close()
                assert snapshots[0][0] is not snapshots[1][0]
                assert snapshots[0][1] is not snapshots[1][1]
                assert snapshots[0][2] is not snapshots[1][2]
        finally:
            await container.close()

    asyncio.run(run())
