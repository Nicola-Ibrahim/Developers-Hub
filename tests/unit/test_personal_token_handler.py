import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from identity.application.api_tokens.create_personal_token.command import CreatePersonalTokenCommand
from identity.application.api_tokens.create_personal_token.handler import CreatePersonalTokenHandler
from identity.application.api_tokens.list_personal_tokens.handler import PersonalTokenQueryHandler
from identity.application.api_tokens.list_personal_tokens.query import ListPersonalTokensQuery
from identity.application.api_tokens.personal_token_policy import PersonalTokenPolicy
from identity.application.api_tokens.revoke_personal_token.command import RevokePersonalTokenCommand
from identity.application.api_tokens.revoke_personal_token.handler import RevokePersonalTokenHandler
from identity.application.api_tokens.rotate_personal_token.command import RotatePersonalTokenCommand
from identity.application.api_tokens.rotate_personal_token.handler import RotatePersonalTokenHandler
from identity.domain.errors import IdentityValidationError
from identity.domain.records import ApiTokenStatus, PasswordSetup, PersonalApiToken


class ProjectAccess:
    async def lock_project_membership_role(self, *_args, **_kwargs):
        return "admin"


def test_token_rotation_and_password_setup_rules_are_domain_behavior():
    now = datetime.now(UTC)
    token = PersonalApiToken(
        uuid4(), "deploy", uuid4(), ("catalog:read",), now + timedelta(hours=1), None, now
    )
    assert token.can_rotate(now=now, allowed_scopes=("catalog:read",))
    assert not token.can_rotate(now=now, allowed_scopes=())
    assert not replace(token, expires_at=now).can_rotate(now=now, allowed_scopes=("catalog:read",))

    setup = PasswordSetup(uuid4(), now + timedelta(minutes=5), None)
    assert setup.can_be_consumed(now=now, user_active=True)
    assert not setup.can_be_consumed(now=now, user_active=False)
    assert not PasswordSetup(setup.user_id, setup.expires_at, now).can_be_consumed(
        now=now, user_active=True
    )


def test_create_and_list_personal_tokens_are_scoped_to_user_project_and_allowed_scopes():
    owner, project_a, project_b = uuid4(), uuid4(), uuid4()

    class Tokens:
        items = []

        async def create_personal_token(self, **fields):
            token_id = uuid4()
            self.items.append(
                PersonalApiToken(
                    token_id,
                    fields["name"],
                    fields["project_id"],
                    fields["scopes"],
                    fields["expires_at"],
                    None,
                    created_at=fields["created_at"],
                )
            )
            return token_id

        async def list_personal_tokens(self, user_id, project_id, **_page):
            assert user_id == owner
            return tuple(
                item for item in self.items if project_id is None or item.project_id == project_id
            )

    class Hasher:
        def digest(self, token):
            return "digest:" + token

    class Generator:
        def generate(self):
            return "one-time-secret"

    tokens, hasher = Tokens(), Hasher()
    creator = CreatePersonalTokenHandler(
        tokens,
        hasher,
        Generator(),
        PersonalTokenPolicy(("catalog:read", "resources:read")),
        ProjectAccess(),
    )
    reader = PersonalTokenQueryHandler(tokens)
    issued = asyncio.run(
        creator.execute(
            CreatePersonalTokenCommand(
                actor_id=owner,
                project_id=project_a,
                name="build",
                scopes=("catalog:read",),
                hours=2,
            )
        )
    )
    assert issued.secret == "one-time-secret"
    assert issued.token.scopes == ("catalog:read",)
    assert asyncio.run(
        reader.execute(ListPersonalTokensQuery(actor_id=owner, project_id=project_a))
    ) == (issued.token,)
    assert (
        asyncio.run(reader.execute(ListPersonalTokensQuery(actor_id=owner, project_id=project_b)))
        == ()
    )
    assert asyncio.run(reader.execute(ListPersonalTokensQuery(actor_id=owner))) == (issued.token,)
    with pytest.raises(IdentityValidationError):
        asyncio.run(
            creator.execute(
                CreatePersonalTokenCommand(
                    actor_id=owner, project_id=project_a, name="wide", scopes=("admin:*",), hours=2
                )
            )
        )


def test_rotation_load_is_scoped_to_owner_before_membership_check():
    owner, project, token_id = uuid4(), uuid4(), uuid4()

    class Tokens:
        locked = False

        async def load_personal_token_for_rotation(self, *, user_id, token_id):
            self.locked = True
            if user_id != owner:
                return None
            return PersonalApiToken(
                token_id,
                "deploy",
                project,
                ("catalog:read",),
                datetime.now(UTC) + timedelta(hours=1),
                None,
                datetime.now(UTC),
            )

    class Hasher:
        def digest(self, value):
            return value

    class Generator:
        def generate(self):
            return "secret"

    tokens = Tokens()
    handler = RotatePersonalTokenHandler(
        tokens,
        Hasher(),
        Generator(),
        PersonalTokenPolicy(("catalog:read",)),
        ProjectAccess(),
    )
    assert not asyncio.run(
        handler.execute(RotatePersonalTokenCommand(actor_id=uuid4(), token_id=token_id))
    ).rotated
    assert tokens.locked


def test_rotation_keeps_expiry_and_scope_ceiling():
    owner, project, old_id = uuid4(), uuid4(), uuid4()
    current = datetime.now(UTC)
    old = PersonalApiToken(
        old_id,
        "deploy",
        project,
        ("catalog:read",),
        current + timedelta(minutes=5),
        None,
        created_at=current - timedelta(hours=1),
    )

    class Tokens:
        async def load_personal_token_for_rotation(self, *, user_id, token_id):
            assert (user_id, token_id) == (owner, old_id)
            return old

        async def rotate_personal_token(self, **kwargs):
            assert kwargs["previous"].token_id == old_id
            assert kwargs["replacement"].scopes == ("catalog:read",)
            self.replacement = kwargs["replacement"]

    class Hasher:
        def digest(self, _value):
            return "digest"

    class Generator:
        def generate(self):
            return "replacement-secret"

    handler = RotatePersonalTokenHandler(
        Tokens(),
        Hasher(),
        Generator(),
        PersonalTokenPolicy(("catalog:read",)),
        ProjectAccess(),
    )
    rotation = asyncio.run(
        handler.execute(RotatePersonalTokenCommand(actor_id=owner, token_id=old_id))
    )
    assert rotation.secret == "replacement-secret"
    assert rotation.token is not None
    assert rotation.token.token_id != old_id
    assert rotation.token.expires_at == old.expires_at
    assert rotation.token.scopes == old.scopes


def test_revoke_handler_has_minimal_dependencies_and_revokes_owned_token():
    owner, project, token_id = uuid4(), uuid4(), uuid4()

    class Tokens:
        async def lock_personal_token(self, _token_id):
            return ApiTokenStatus(token_id, owner, project, None)

        async def revoke_personal_token(self, **kwargs):
            assert kwargs["user_id"] == owner
            assert kwargs["token_id"] == token_id
            return True

    handler = RevokePersonalTokenHandler(Tokens())
    assert asyncio.run(
        handler.execute(RevokePersonalTokenCommand(actor_id=owner, token_id=token_id))
    ).revoked
