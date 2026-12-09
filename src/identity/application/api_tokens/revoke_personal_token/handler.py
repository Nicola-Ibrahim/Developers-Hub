from datetime import UTC, datetime

from identity.application.api_tokens.revoke_personal_token.command import RevokePersonalTokenCommand
from identity.application.shared.results import PersonalTokenRevocation
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from shared.mediator import command_handler


@command_handler(RevokePersonalTokenCommand)
class RevokePersonalTokenHandler:
    def __init__(self, tokens: ApiTokenRepository) -> None:
        self.tokens = tokens

    async def execute(self, command: RevokePersonalTokenCommand) -> PersonalTokenRevocation:
        locked_token = await self.tokens.lock_personal_token(command.token_id)
        if locked_token is None or locked_token.user_id != command.actor_id:
            return PersonalTokenRevocation(command.token_id, revoked=False)
        now = datetime.now(UTC)
        revoked = await self.tokens.revoke_personal_token(
            user_id=command.actor_id,
            token_id=command.token_id,
            now=now,
        )
        return PersonalTokenRevocation(command.token_id, revoked=revoked)
