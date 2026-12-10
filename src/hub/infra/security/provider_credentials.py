"""Encrypt connector access tokens with connector-bound authenticated data."""

import json
from typing import cast
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken

from hub.application.interfaces.provider_credentials import ProviderCredentialCipher
from hub.application.shared.errors import PlatformRequestError


class FernetProviderCredentialCipher(ProviderCredentialCipher):
    def __init__(self, key: str, key_id: str) -> None:
        self._fernet = Fernet(key.encode())
        self._key_id = key_id

    @property
    def key_id(self) -> str:
        return self._key_id

    def encrypt(self, connector_id: UUID, access_token: str) -> bytes:
        payload = json.dumps({"connector_id": str(connector_id), "access_token": access_token})
        return self._fernet.encrypt(payload.encode())

    def decrypt(self, connector_id: UUID, ciphertext: bytes, key_id: str) -> str:
        if key_id != self.key_id:
            raise PlatformRequestError(
                "connector_credential_unavailable",
                "ProviderIntegration credential key is unavailable",
                503,
            )
        try:
            payload = json.loads(self._fernet.decrypt(ciphertext))
        except (InvalidToken, ValueError, TypeError) as error:
            raise PlatformRequestError(
                "connector_credential_invalid", "ProviderIntegration credential is invalid", 503
            ) from error
        if payload.get("connector_id") != str(connector_id) or not isinstance(
            payload.get("access_token"), str
        ):
            raise PlatformRequestError(
                "connector_credential_invalid", "ProviderIntegration credential is invalid", 503
            )
        return cast(str, payload["access_token"])
