"""Separate HMAC domains for tenant credentials and normalized customer phones."""

import hmac
import re

from .config import Settings


class IdentityError(Exception):
    pass


def digest(settings: Settings, domain: str, value: str) -> bytes:
    key = settings.identity_hmac_key
    if not key or len(key.get_secret_value()) < 32 or key == settings.payload_encryption_key:
        raise IdentityError("identity_configuration")
    return hmac.digest(key.get_secret_value().encode(), (domain + "\0" + value).encode(), "sha256")


def tenant_code(settings, key: str) -> str:
    return "v1:" + digest(settings, "tenant", key).hex()


def fingerprint(settings, code: str, phone: str | None) -> bytes | None:
    number = re.sub(r"[\s()-]", "", phone or "")
    match = re.fullmatch(r"(?:\+?91|0)?([0-9]{10})", number)
    if not match:
        return None
    return digest(settings, "phone/" + code, match[1])
