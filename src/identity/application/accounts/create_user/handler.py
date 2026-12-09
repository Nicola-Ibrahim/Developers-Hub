import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from identity.application.accounts.create_user.command import CreateUserCommand
from identity.application.interfaces.security import PasswordHasher
from identity.application.shared.results import UserCreated
from identity.domain.aggregates.user import User
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.value_objects.password import Password
from identity.domain.value_objects.user_name import UserName
from shared.mediator import command_handler


@command_handler(CreateUserCommand)
class CreateUserHandler:
    def __init__(self, users: UserRepository, passwords: PasswordHasher) -> None:
        self.users = users
        self.passwords = passwords

    async def execute(self, command: CreateUserCommand) -> UserCreated:
        user_name = UserName(command.user_name)
        password = Password(command.password)
        user = User.register(uuid4(), user_name, password)
        encoded = await asyncio.to_thread(self.passwords.hash, password.value)

        now = datetime.now(UTC)
        user_id = await self.users.create_user(user, encoded, now)
        return UserCreated(user_id, user.user_name.value)
