"""Application workflow for establishing a password-authenticated session."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.login.result import LoginRejected, LoginResult
from identity.application.interfaces.security import PasswordHasher, TokenGenerator, TokenHasher
from identity.application.interfaces.session_tokens import SessionTokenIssuer
from identity.contracts import AuthenticatedPrincipal
from identity.domain.aggregates.login_throttle import LoginThrottlePolicy
from identity.domain.aggregates.session import Session
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserCredentials, UserRepository
from identity.domain.value_objects.username import Username
from shared.mediator import command_handler


@command_handler(LoginCommand)
class LoginHandler:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        passwords: PasswordHasher,
        tokens: TokenGenerator,
        hasher: TokenHasher,
        session_token_issuer: SessionTokenIssuer,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.passwords = passwords
        self.tokens = tokens
        self.hasher = hasher
        self.session_token_issuer = session_token_issuer
        self.throttle_policy = LoginThrottlePolicy()

    async def execute(self, command: LoginCommand) -> LoginResult | LoginRejected:
        """Single-phase use for direct in-memory handlers; the Facade splits DB phases."""
        username = Username(command.username)
        credentials = await self.get_credentials(username)
        accepted, replacement_hash = await self.verify_credentials(command, credentials)
        return await self.persist_attempt(username, credentials, accepted, replacement_hash)

    async def get_credentials(self, username: Username) -> UserCredentials | None:
        """Load the first-phase snapshot; callers close that transaction before verification."""
        return await self.users.get_credentials_by_username(username)

    async def verify_credentials(
        self, command: LoginCommand, credentials: UserCredentials | None
    ) -> tuple[bool, str | None]:
        password_matches = await asyncio.to_thread(
            self.passwords.verify,
            command.password,
            credentials.password_hash if credentials is not None else None,
        )
        accepted = (
            credentials.user.accepts_credentials(password_matches=password_matches)
            if credentials is not None
            else False
        )
        replacement_hash = None
        if (
            credentials is not None
            and accepted
            and self.passwords.needs_rehash(credentials.password_hash)
        ):
            replacement_hash = await asyncio.to_thread(self.passwords.hash, command.password)
        return accepted, replacement_hash

    async def persist_attempt(
        self,
        username: Username,
        credentials: UserCredentials | None,
        accepted: bool,
        replacement_hash: str | None,
    ) -> LoginResult | LoginRejected:
        """Revalidate and persist the attempt, throttle, password rehash, and session atomically."""
        now = datetime.now(UTC)
        state = await self.users.load_login_attempt_state(
            username=username,
            username_digest=self.hasher.digest(username.value),
            now=now,
        )
        if state.throttle.is_locked(now):
            return LoginRejected()

        current = state.credentials
        credential_snapshot_matches = (
            credentials is not None
            and current is not None
            and current.user.id == credentials.user.id
            and current.user.security_version == credentials.user.security_version
        )
        if not accepted or not credential_snapshot_matches or current is None:
            await self.users.save_login_throttle(
                state.throttle.record_failure(now, self.throttle_policy)
            )
            return LoginRejected()

        await self.users.save_login_throttle(state.throttle.reset(now))
        user = current.user
        if replacement_hash is not None:
            hash_saved = await self.users.replace_login_password_hash(
                user_id=user.id,
                expected_version=user.security_version,
                password_hash=replacement_hash,
            )
            if not hash_saved:
                await self.users.save_login_throttle(
                    state.throttle.record_failure(now, self.throttle_policy)
                )
                return LoginRejected()

        session = Session.start(uuid4(), user, now)
        session_token = self.session_token_issuer.issue(
            str(user.id), session.id, now, session.expiry.absolute_at
        )
        csrf_token = self.tokens.generate()
        await self.sessions.add(
            session,
            token_digest=self.hasher.digest(session_token),
            csrf_digest=self.hasher.digest(csrf_token),
        )
        return LoginResult(
            session_token,
            csrf_token,
            # The public principal exposes identifiers only; the secret stays in LoginResult.
            AuthenticatedPrincipal(user.id, session.id),
            session.expiry.absolute_at,
        )
