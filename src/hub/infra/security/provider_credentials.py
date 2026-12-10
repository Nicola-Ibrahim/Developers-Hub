"""Encrypt connector access tokens with connector-bound authenticated data."""

import json
from typing import cast
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken

from hub.application.interfaces.provider_credentials import ProviderCredentialCipher
from hub.application.shared.errors import HubApplicationError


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
            raise HubApplicationError(
                "connector_credential_unavailable",
                "ProviderIntegration credential key is unavailable",
                kind="unavailable",
            )
        try:
            payload = json.loads(self._fernet.decrypt(ciphertext))
        except (InvalidToken, ValueError, TypeError) as error:
            raise HubApplicationError(
                "connector_credential_invalid",
                "ProviderIntegration credential is invalid",
                kind="unavailable",
            ) from error
        if payload.get("connector_id") != str(connector_id) or not isinstance(
            payload.get("access_token"), str
        ):
            raise HubApplicationError(
                "connector_credential_invalid",
                "ProviderIntegration credential is invalid",
                kind="unavailable",
            )
        return cast(str, payload["access_token"])
