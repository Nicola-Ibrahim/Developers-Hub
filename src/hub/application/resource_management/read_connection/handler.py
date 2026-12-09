from urllib.parse import quote

from hub.application.interfaces.resources import (
    ResourceCredentialCipher,
    ResourceRepository,
)
from hub.application.resource_management.read_connection.query import (
    DatabaseConnection,
    GetDatabaseConnectionQuery,
)
from hub.application.shared.errors import PlatformRequestError
from hub.domain.errors import DomainError
from shared.mediator import query_handler


@query_handler(GetDatabaseConnectionQuery)
class GetDatabaseConnectionQueryHandler:
    def __init__(
        self, repository: ResourceRepository, cipher: ResourceCredentialCipher | None
    ) -> None:
        self.repository, self.cipher = repository, cipher

    async def execute(self, query: GetDatabaseConnectionQuery) -> DatabaseConnection:
        assert query.project_id is not None
        assert query.actor_id is not None
        if self.cipher is None:
            raise PlatformRequestError(
                "credentials_unavailable", "Resource access is unavailable", 503
            )
        lifecycle = await self.repository.load_lifecycle_for_update(
            project_id=query.project_id, resource_id=query.resource_id, shared_lock=True
        )
        now = await self.repository.current_time()
        try:
            lifecycle.require_connection(now)
        except DomainError as error:
            raise PlatformRequestError(
                "resource_not_ready", "Resource access is not available", 409
            ) from error
        secret = await self.repository.connection(
            project_id=query.project_id,
            actor_id=query.actor_id,
            resource_id=query.resource_id,
            now=now,
        )
        credentials = self.cipher.decrypt(secret.resource_id, secret.ciphertext, secret.key_id)
        hostpart = f"[{secret.host}]" if ":" in secret.host else secret.host
        return DatabaseConnection(
            connection_string=(
                f"postgresql://{quote(credentials.user, safe='')}:"
                f"{quote(credentials.password, safe='')}@{hostpart}:{secret.port}/"
                f"{quote(credentials.database, safe='')}"
            ),
            host=secret.host,
            port=secret.port,
            database=credentials.database,
            user=credentials.user,
            instructions=(
                "Connect from the configured developer host or approved tunnel. "
                "This temporary database and its stored data are removed "
                "on deletion or lease expiry."
            ),
        )
