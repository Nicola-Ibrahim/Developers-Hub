"""Encryption boundary for provider connector credentials."""

from abc import ABC, abstractmethod
from uuid import UUID


class ProviderCredentialCipher(ABC):
    @property
    @abstractmethod
    def key_id(self) -> str: ...

    @abstractmethod
    def encrypt(self, connector_id: UUID, access_token: str) -> bytes: ...

    @abstractmethod
    def decrypt(self, connector_id: UUID, ciphertext: bytes, key_id: str) -> str: ...
