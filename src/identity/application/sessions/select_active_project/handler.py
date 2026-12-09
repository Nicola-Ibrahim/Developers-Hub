from datetime import UTC, datetime

from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.sessions.select_active_project.command import (
    SelectActiveProjectCommand,
)
from identity.application.shared.results import ActiveProjectSelected
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.session_errors import SessionAuthenticationRejected
from shared.mediator import command_handler


@command_handler(SelectActiveProjectCommand)
class SelectActiveProjectHandler:
    def __init__(
        self,
        repository: SessionRepository,
        hasher: TokenHasher,
        generator: TokenGenerator,
    ) -> None:
        self.repository = repository
        self.hasher = hasher
        self.generator = generator

    async def execute(self, command: SelectActiveProjectCommand) -> ActiveProjectSelected:
        assert command.actor_id is not None
        assert command.authenticated_session_id is not None
        now = datetime.now(UTC)
        session = await self.repository.load_for_revocation(
            command.actor_id, command.authenticated_session_id
        )
        if session is None:
            raise SessionAuthenticationRejected()
        selected = session.select_project(command.project_id, now)
        await self.repository.save(selected)
        csrf = self.generator.generate()
        await self.repository.rotate_csrf(
            command.authenticated_session_id, self.hasher.digest(csrf)
        )
        return ActiveProjectSelected(
            command.authenticated_session_id,
            command.project_id,
            csrf,
        )
