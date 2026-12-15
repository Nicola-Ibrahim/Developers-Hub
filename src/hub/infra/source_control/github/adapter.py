"""Application-facing GitHub adapter composed from one shared transport."""

from typing import Any

from hub.infra.source_control.github.authorization import GitHubAuthorizationOperations
from hub.infra.source_control.github.client import GitHubTransport
from hub.infra.source_control.github.delivery import GitHubDeliveryOperations
from hub.infra.source_control.github.repositories import GitHubRepositoryOperations
from hub.infra.source_control.github.source import GitHubSourceOperations


class GitHubAdapter(GitHubTransport):
    """Compose source, repository, and delivery operations over one token cache/transport."""

    def __init__(
        self,
        api_url: str = "https://api.github.com",
        *,
        app_id: str | None = None,
        app_private_key: str | None = None,
        oauth_client_id: str | None = None,
        oauth_client_secret: str | None = None,
        oauth_callback_url: str | None = None,
    ) -> None:
        super().__init__(
            api_url,
            app_id=app_id,
            app_private_key=app_private_key,
            oauth_client_id=oauth_client_id,
            oauth_client_secret=oauth_client_secret,
            oauth_callback_url=oauth_callback_url,
        )
        self._authorization = GitHubAuthorizationOperations(self)
        self._repositories = GitHubRepositoryOperations(self, self._authorization)
        self._source = GitHubSourceOperations(self)
        self._delivery = GitHubDeliveryOperations(self)
        self._operations = (
            self._authorization,
            self._repositories,
            self._source,
            self._delivery,
        )

    def __getattr__(self, name: str) -> Any:
        for operations in self._operations:
            operation = getattr(type(operations), name, None)
            if operation is not None:
                return operation.__get__(operations, type(operations))
        raise AttributeError(name)
