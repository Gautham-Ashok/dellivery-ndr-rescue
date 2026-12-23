"""Authenticated envelopes bound to a particular proposal or operation."""

from cryptography.fernet import Fernet, InvalidToken

from ..core.config import Settings


class ProtectionError(Exception):
    def __init__(self):
        super().__init__("Protected payload unavailable")


class PayloadProtection:
    def __init__(self, settings: Settings):
        key = settings.payload_encryption_key
        if not key:
            raise ProtectionError()
        try:
            self._cipher = Fernet(key.get_secret_value().encode("ascii"))
        except ValueError:
            raise ProtectionError() from None

    def seal(self, context: str, payload: bytes) -> bytes:
        return self._cipher.encrypt(context.encode() + b"\0" + payload)

    def open(self, context: str, ciphertext: bytes | None) -> bytes:
        if not ciphertext:
            raise ProtectionError()
        try:
            stored, _, payload = self._cipher.decrypt(ciphertext).partition(b"\0")
        except InvalidToken:
            raise ProtectionError() from None
        if stored != context.encode():
            raise ProtectionError()
        return payload
