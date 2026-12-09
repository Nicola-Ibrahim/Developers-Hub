from datetime import UTC, datetime

from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.shared.results import PersonalTokenRotation
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.records import ApiTokenAuditEvent
from shared.mediator import command_handler


@command_handler(RotatePersonalTokenCommand)
class RotatePersonalTokenHandler:
    def __init__(
        self,
        tokens: ApiTokenRepository,
        hasher: TokenHasher,
        generator: TokenGenerator,
        token_policy: PersonalTokenPolicy,
    ) -> None:
        self.tokens = tokens
        self.hasher, self.generator = hasher, generator
        self.token_policy = token_policy

    async def execute(self, command: RotatePersonalTokenCommand) -> PersonalTokenRotation:
        locked_token = await self.tokens.lock_personal_token(command.token_id)
        if locked_token is None or locked_token.user_id != command.actor_id:
            return PersonalTokenRotation(None)
        now, secret = datetime.now(UTC), self.generator.generate()
        token = await self.tokens.rotate_personal_token(
            user_id=command.actor_id,
            token_id=command.token_id,
            digest=self.hasher.digest(secret),
            now=now,
            allowed_scopes=self.token_policy.allowed_scopes,
        )
        if token is None:
            return PersonalTokenRotation(None)
        await self.tokens.record_token_audit(
            ApiTokenAuditEvent(
                command.actor_id, token.project_id, "token_rotated", "succeeded", token.token_id
            )
        )
        return PersonalTokenRotation(token, secret)
