"""Application orchestration for password login."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from identity.application.authentication.login.command import LoginCommand
from identity.application.authentication.login.result import LoginRejected, LoginResult
from identity.application.interfaces.security import PasswordHasher, TokenGenerator, TokenHasher
from identity.application.interfaces.session_tokens import SessionTokenIssuer
from identity.domain.aggregates.login_throttle import LoginThrottlePolicy
from identity.domain.aggregates.user import User
from identity.domain.interfaces.session_repository import SessionRepository
from identity.domain.interfaces.user_repository import UserRepository
from identity.domain.records import AccountCredentials, SessionPrincipal
from identity.domain.session_errors import SessionAuthenticationRejected
from identity.domain.value_objects.credential_version import CredentialVersion
from identity.domain.value_objects.session_expiry import SessionExpiry
from identity.domain.value_objects.user_name import UserName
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
        name = UserName(command.user_name).value
        account = await self.load_account(name)
        accepted, replacement_hash = await self.prepare_login(command, account)
        return await self.persist_login(command, name, account, accepted, replacement_hash)

    async def load_account(self, user_name: str) -> AccountCredentials | None:
        """Read the credential snapshot; the Module commits this read phase."""
        return await self.users.find_login_account(UserName(user_name).value)

    async def prepare_login(
        self, command: LoginCommand, account: AccountCredentials | None
    ) -> tuple[bool, str | None]:
        """Verify/hash credentials in memory, after the read transaction has closed."""
        password_matches = await asyncio.to_thread(
            self.passwords.verify,
            command.password,
            account.password_hash if account is not None else None,
        )
        accepted = False
        if account is not None:
            user = User(
                account.user_id,
                UserName(account.user_name),
                CredentialVersion(account.credential_version),
                account.active,
            )
            accepted = user.accepts_credentials(password_matches=password_matches)
        replacement_hash = None
        if account is not None and accepted and self.passwords.needs_rehash(account.password_hash):
            replacement_hash = await asyncio.to_thread(self.passwords.hash, command.password)
        return accepted, replacement_hash

    async def persist_login(
        self,
        command: LoginCommand,
        name: str,
        account: AccountCredentials | None,
        accepted: bool,
        replacement_hash: str | None,
    ) -> LoginResult | LoginRejected:
        """Revalidate the credential version and persist login/session atomically."""
        now = datetime.now(UTC)
        state = await self.users.load_login_attempt_state(
            user_name=name,
            username_digest=self.hasher.digest(name),
            now=now,
        )
        if state.throttle.is_locked(now):
            await self.users.record_login_rejected(state.user_id, now)
            return LoginRejected()

        version_revalidated = (
            account is not None
            and state.user_id == account.user_id
            and state.credential_version == account.credential_version
        )
        credentials_accepted = (
            accepted
            and version_revalidated
            and state.active
            and state.password_hash is not None
            and state.user_id is not None
            and state.credential_version is not None
        )
        if not credentials_accepted:
            await self.users.save_login_throttle(state.throttle.reject(now, self.throttle_policy))
            await self.users.record_login_rejected(state.user_id, now)
            return LoginRejected()
        if state.user_id is None or state.credential_version is None:
            return LoginRejected()

        await self.users.save_login_throttle(state.throttle.accept(now))
        if replacement_hash is not None:
            password_hash_saved = await self.users.replace_login_password_hash(
                user_id=state.user_id,
                expected_version=state.credential_version,
                password_hash=replacement_hash,
            )
            if not password_hash_saved:
                await self.users.save_login_throttle(
                    state.throttle.reject(now, self.throttle_policy)
                )
                await self.users.record_login_rejected(state.user_id, now)
                return LoginRejected()

        result = await self._issue_credentials(
            self.sessions,
            state.user_id,
            state.user_name,
            state.credential_version,
            now,
        )
        (principal, _, expires), token, csrf = result
        project_id = command.project_id
        if project_id is not None:
            selected = await self.sessions.select_project(
                token_digest=self.hasher.digest(token),
                project_id=project_id,
                now=datetime.now(UTC),
            )
            if selected is None:
                await self.sessions.logout(self.hasher.digest(token), datetime.now(UTC))
                raise SessionAuthenticationRejected()
            principal = selected
        return LoginResult(token, csrf, replace(principal, csrf_token=csrf), expires)

    async def _issue_credentials(
        self,
        sessions: SessionRepository,
        user_id: UUID,
        user_name: str,
        credential_version: int,
        now: datetime,
    ) -> tuple[tuple[SessionPrincipal, UUID, datetime], str, str]:
        token = self.session_token_issuer.issue(
            str(user_id), now, SessionExpiry.from_login(now).absolute_at
        )
        csrf = self.tokens.generate()
        session = await sessions.create_login_session(
            user_id=user_id,
            user_name=user_name,
            credential_version=credential_version,
            token_digest=self.hasher.digest(token),
            csrf_digest=self.hasher.digest(csrf),
            now=now,
        )
        return session, token, csrf
