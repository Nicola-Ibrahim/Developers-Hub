"""Profile use cases receive identity only from trusted ACTION context."""

import asyncio
from uuid import uuid4

import pytest

from identity.application.profile.get_profile.handler import GetProfileHandler
from identity.application.profile.get_profile.query import GetProfileQuery
from identity.application.profile.update_profile.command import UpdateProfileCommand
from identity.application.profile.update_profile.handler import UpdateProfileHandler
from identity.contracts import AuthenticatedPrincipal
from identity.domain.errors import IdentityValidationError
from identity.domain.records import AccountProfile


def test_profile_read_and_update_use_injected_principal():
    user_id = uuid4()
    principal = AuthenticatedPrincipal(user_id, uuid4())

    class Users:
        owner_ids = []

        async def load_profile(self, requested_user_id):
            self.owner_ids.append(requested_user_id)
            return AccountProfile(requested_user_id, "immutable-name", None)

        async def update_profile(self, *, user_id, display_name):
            self.owner_ids.append(user_id)
            return AccountProfile(user_id, "immutable-name", display_name)

    users = Users()
    profile = asyncio.run(GetProfileHandler(users, principal).execute(GetProfileQuery()))
    updated = asyncio.run(
        UpdateProfileHandler(users, principal).execute(UpdateProfileCommand(display_name="Alice"))
    )
    cleared = asyncio.run(
        UpdateProfileHandler(users, principal).execute(UpdateProfileCommand(display_name=None))
    )

    assert profile.user_id == updated.user_id == user_id
    assert updated.display_name == "Alice"
    assert cleared.display_name is None
    assert users.owner_ids == [user_id, user_id, user_id]


@pytest.mark.parametrize("display_name", ["", "   ", "x" * 101])
def test_profile_validation_rejects_invalid_display_name_before_persistence(display_name):
    with pytest.raises(IdentityValidationError):
        asyncio.run(
            UpdateProfileHandler(object(), AuthenticatedPrincipal(uuid4(), uuid4())).execute(
                UpdateProfileCommand(display_name=display_name)
            )
        )


def test_profile_messages_contain_only_business_input():
    query = GetProfileQuery()
    command = UpdateProfileCommand(display_name=None)
    assert not type(query).model_fields
    assert set(type(command).model_fields) == {"display_name"}
