import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from identity.application.interfaces.security import PasswordHasher
from identity.application.users.create_user.command import CreateUserCommand
from identity.application.users.create_user.result import UserCreated
from identity.domain.aggregates.user import User
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.value_objects.new_password import NewPassword
from identity.domain.value_objects.username import Username
from shared.mediator import command_handler


@command_handler(CreateUserCommand)
class CreateUserHandler:
    def __init__(self, users: UserRepository, passwords: PasswordHasher) -> None:
        self.users = users
        self.passwords = passwords

    async def execute(self, command: CreateUserCommand) -> UserCreated:
        username = Username(command.username)
        password = NewPassword(command.password)
        now = datetime.now(UTC)
        user = User.register(uuid4(), username, now)
        encoded = await asyncio.to_thread(self.passwords.hash, password.value)

        user_id = await self.users.add(user, encoded)
        return UserCreated(user_id, user.username.value)
