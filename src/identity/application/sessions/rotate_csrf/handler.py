from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.sessions.rotate_csrf.command import RotateCsrfCommand
from identity.application.shared.results import CsrfTokenRotated
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.session_errors import SessionAuthenticationRejected
from shared.mediator import command_handler


@command_handler(RotateCsrfCommand)
class RotateCsrfHandler:
    def __init__(
        self,
        repository: SessionRepository,
        hasher: TokenHasher,
        generator: TokenGenerator,
    ) -> None:
        self.repository = repository
        self.hasher = hasher
        self.generator = generator

    async def execute(self, command: RotateCsrfCommand) -> CsrfTokenRotated:
        assert command.actor_id is not None
        assert command.authenticated_session_id is not None
        session = await self.repository.load_for_revocation(
            command.actor_id, command.authenticated_session_id
        )
        if session is None:
            raise SessionAuthenticationRejected()
        csrf = self.generator.generate()
        await self.repository.rotate_csrf(
            command.authenticated_session_id, self.hasher.digest(csrf)
        )
        return CsrfTokenRotated(command.authenticated_session_id, csrf)
