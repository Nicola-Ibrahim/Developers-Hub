from urllib.parse import quote

from hub.application.interfaces.resources import (
    ResourceCredentialCipher,
    ResourceRepository,
)
from hub.application.resource_management.read_connection.query import (
    DatabaseConnection,
    ReadDatabaseConnection,
)
from hub.application.shared.dto import require_resolved_access
from hub.application.shared.errors import PlatformRequestError
from shared.mediator import QueryHandler


class GetDatabaseConnectionQueryHandler(QueryHandler[ReadDatabaseConnection]):
    def __init__(
        self, repository: ResourceRepository, cipher: ResourceCredentialCipher | None
    ) -> None:
        self.repository, self.cipher = repository, cipher

    async def execute(self, query: ReadDatabaseConnection) -> DatabaseConnection:
        access = require_resolved_access(query.access)
        if self.cipher is None:
            raise PlatformRequestError(
                "credentials_unavailable", "Resource access is unavailable", 503
            )
        secret = await self.repository.connection(access=access, resource_id=query.resource_id)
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
