"""User account identity and credential lifecycle rules."""

from dataclasses import dataclass, replace
from uuid import UUID

from identity.domain.errors import IdentityValidationError
from identity.domain.value_objects.credential_version import CredentialVersion
from identity.domain.value_objects.password import Password
from identity.domain.value_objects.user_name import UserName


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    user_name: UserName
    credential_version: CredentialVersion
    active: bool

    @classmethod
    def register(cls, user_id: UUID, user_name: UserName, password: Password) -> "User":
        """Create a new account from already validated domain values."""
        return cls(user_id, user_name, CredentialVersion(1), True)

    def accepts_credentials(self, *, password_matches: bool) -> bool:
        return self.active and password_matches

    def require_password_setup_eligibility(self) -> None:
        if not self.active:
            raise IdentityValidationError("User does not exist or is disabled")

    def change_credentials(self, password: Password) -> "User":
        if not self.active:
            raise IdentityValidationError("A disabled account cannot change credentials")
        return replace(self, credential_version=self.credential_version.next())

    def set_active(self, active: bool) -> "User":
        if active == self.active:
            return self
        return replace(self, active=active, credential_version=self.credential_version.next())
