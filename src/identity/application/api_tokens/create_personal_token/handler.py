from datetime import UTC, datetime, timedelta

from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.application.interfaces.security import TokenGenerator, TokenHasher
from identity.application.shared.results import PersonalTokenIssued
from identity.domain.errors import IdentityValidationError
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.interfaces.project_access import IdentityProjectAccess
from identity.domain.records import PersonalApiToken
from identity.domain.value_objects.personal_token_name import PersonalTokenName
from identity.domain.value_objects.token_lifetime import TokenLifetime
from identity.domain.value_objects.token_scopes import TokenScopes
from shared.mediator import command_handler


@command_handler(CreatePersonalTokenCommand)
class CreatePersonalTokenHandler:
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

    async def execute(self, command: CreatePersonalTokenCommand) -> PersonalTokenIssued:
        project_id = command.project_id
        if project_id is None:
            raise IdentityValidationError("Select a project before creating a token")
        name = PersonalTokenName(command.name).value
        lifetime = TokenLifetime(command.hours)
        scopes = TokenScopes.select(
            command.scopes,
            allowed=self.token_policy.allowed_scopes,
            defaults=self.token_policy.allowed_scopes,
        ).values
        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=lifetime.hours)
        if not await self.project_access.lock_project_membership_role(
            command.actor_id, project_id, shared=False
        ):
            raise IdentityValidationError("Current project membership is required")
        secret = self.generator.generate()
        token_id = await self.tokens.create_personal_token(
            user_id=command.actor_id,
            project_id=project_id,
            name=name,
            digest=self.hasher.digest(secret),
            scopes=scopes,
            created_at=now,
            expires_at=expires_at,
        )
        token = PersonalApiToken(
            token_id, name, project_id, scopes, expires_at, None, created_at=now
        )
        return PersonalTokenIssued(token, secret)
