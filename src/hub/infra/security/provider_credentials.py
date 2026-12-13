"""Encrypt connector access tokens with connector-bound authenticated data."""

import json
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken

from hub.application.interfaces.integrations import (
    ProviderCredential,
    ProviderCredentialCipher,
    ProviderCredentialError,
)


class FernetProviderCredentialCipher(ProviderCredentialCipher):
    def __init__(self, key: str, key_id: str) -> None:
        self._fernet = Fernet(key.encode())
        self._key_id = key_id

    @property
    def key_id(self) -> str:
        return self._key_id

    def encrypt(self, connector_id: UUID, credential: ProviderCredential) -> bytes:
        if not isinstance(credential, ProviderCredential):
            raise ValueError("Provider credential is invalid.")
        payload = json.dumps(
            {
                "connector_id": str(connector_id),
                "access_token": credential.access_token,
                "installation_id": credential.installation_id,
            }
        )
        return self._fernet.encrypt(payload.encode())

    def decrypt(self, connector_id: UUID, ciphertext: bytes, key_id: str) -> ProviderCredential:
        if key_id != self.key_id:
            raise ProviderCredentialError("connector_credential_unavailable")
        try:
            payload = json.loads(self._fernet.decrypt(ciphertext))
        except (InvalidToken, ValueError, TypeError) as error:
            raise ProviderCredentialError("connector_credential_invalid") from error
        if not isinstance(payload, dict) or payload.get("connector_id") != str(connector_id):
            raise ProviderCredentialError("connector_credential_invalid")
        access_token = payload.get("access_token")
        installation_id = payload.get("installation_id")
        try:
            # Existing encrypted connector rows contain only access_token.
            if installation_id is None and isinstance(access_token, str):
                return ProviderCredential(access_token=access_token)
            return ProviderCredential(
                access_token=access_token if isinstance(access_token, str) else None,
                installation_id=installation_id,
            )
        except ValueError as error:
            raise ProviderCredentialError("connector_credential_invalid") from error
