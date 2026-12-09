from datetime import UTC, datetime

from identity.application.api_tokens.revoke_api_token.command import RevokeApiTokenCommand
from identity.application.shared.results import ApiTokenRevocation
from identity.domain.interfaces.api_token_repository import ApiTokenRepository
from identity.domain.records import ApiTokenAuditEvent
from shared.mediator import command_handler


@command_handler(RevokeApiTokenCommand)
class RevokeApiTokenHandler:
    def __init__(self, repository: ApiTokenRepository) -> None:
        self.repository = repository

    async def execute(self, command: RevokeApiTokenCommand) -> ApiTokenRevocation:
        return await self._revoke(self.repository, command)

    async def _revoke(
        self, repository: ApiTokenRepository, command: RevokeApiTokenCommand
    ) -> ApiTokenRevocation:
        token_id = command.token_id
        token = await repository.find_api_token(token_id)
        if token is None:
            return ApiTokenRevocation(token_id, revoked=False)
        if token.revoked_at is None:
            revoked_at = datetime.now(UTC)
            await repository.revoke_api_token(token_id, revoked_at)
            await repository.record_token_audit(
                ApiTokenAuditEvent(
                    actor_id=token.user_id,
                    project_id=token.project_id,
                    action="token_revoked",
                    outcome="succeeded",
                    request_id=token.token_id,
                )
            )
        return ApiTokenRevocation(token_id, revoked=True)
