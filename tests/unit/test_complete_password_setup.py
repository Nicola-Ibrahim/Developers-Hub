import asyncio

import pytest

from identity.application.users.complete_password_setup.command import CompletePasswordSetupCommand
from identity.application.users.complete_password_setup.handler import CompletePasswordSetupHandler
from identity.domain.errors import IdentityValidationError


def test_missing_password_setup_secret_returns_an_intentional_generic_failure() -> None:
    class Users:
        async def load_password_setup_for_update(self, _digest):
            return None

    class TokenHasher:
        @staticmethod
        def digest(_secret):
            return "digest"

    handler = CompletePasswordSetupHandler(Users(), object(), object(), TokenHasher())
    command = CompletePasswordSetupCommand(secret="one-time-secret", new_password="Strong-pass-123")

    with pytest.raises(IdentityValidationError, match="invalid or expired"):
        asyncio.run(handler.persist(command, "encoded-password"))
