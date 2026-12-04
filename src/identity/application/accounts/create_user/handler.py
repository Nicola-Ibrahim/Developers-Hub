import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.interfaces.identity_transactions import IdentityTransaction
from identity.application.interfaces.security import PasswordHasher
from identity.domain.aggregates.user import User
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.value_objects.password import Password
from identity.domain.value_objects.user_name import UserName


class CreateUserHandler:
    def __init__(self, transaction: IdentityTransaction, passwords: PasswordHasher) -> None:
        self.transaction = transaction
        self.passwords = passwords

    async def execute(self, command: CreateUserCommand) -> UUID:
        user_name = UserName(command.user_name)
        password = Password(command.password)
        user = User.register(uuid4(), user_name, password)
        encoded = await asyncio.to_thread(self.passwords.hash, password.value)

        async def create(users: UserRepository, _sessions: SessionRepository) -> UUID:
            return await users.create_user(user, encoded, command.actor_id, datetime.now(UTC))

        return await self.transaction.run(create)
