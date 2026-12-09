from datetime import UTC, datetime
from uuid import uuid4

from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.shared.results import PersonalTokenRotation
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.interfaces.project_access import IdentityProjectAccess
from shared.mediator import command_handler


@command_handler(RotatePersonalTokenCommand)
class RotatePersonalTokenHandler:
    def __init__(
        self,
        tokens: ApiTokenRepository,
        hasher: TokenHasher,
        generator: TokenGenerator,
        token_policy: PersonalTokenPolicy,
        project_access: IdentityProjectAccess,
    ) -> None:
        self.tokens = tokens
        self.hasher, self.generator = hasher, generator
        self.token_policy = token_policy
        self.project_access = project_access

    async def execute(self, command: RotatePersonalTokenCommand) -> PersonalTokenRotation:
        token = await self.tokens.load_personal_token_for_rotation(
            user_id=command.actor_id, token_id=command.token_id
        )
        if token is None:
            return PersonalTokenRotation(None)
        if not await self.project_access.lock_project_membership_role(
            command.actor_id, token.project_id, shared=False
        ):
            return PersonalTokenRotation(None)
        now, secret = datetime.now(UTC), self.generator.generate()
        rotation = token.rotate(
            token_id=uuid4(),
            now=now,
            allowed_scopes=self.token_policy.allowed_scopes,
        )
        if rotation is None:
            return PersonalTokenRotation(None)
        previous, replacement = rotation
        await self.tokens.rotate_personal_token(
            previous=previous,
            replacement=replacement,
            digest=self.hasher.digest(secret),
        )
        return PersonalTokenRotation(replacement, secret)
