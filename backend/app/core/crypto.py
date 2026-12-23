"""Encryption of personal data at rest (owner name, address, phone).

Fernet (AES-128-CBC + HMAC-SHA256), as Indicus uses for credentials. Unlike Indicus
there is no fallback to another secret: outside development the app will not start
without PII_ENCRYPTION_KEY, because a predictable key would make the encryption
meaningless. In development a fixed key is used and a warning is logged.

Decrypt only at the moment the data is needed (printing a challan). Never log the
result, never return it from the API, never send it to Indicus or a model.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from typing import Any

from cryptography.fernet import Fernet

from app.config import settings

logger = logging.getLogger(__name__)
_fernet: Fernet | None = None


class MissingKey(RuntimeError):
    pass


def _key() -> bytes:
    secret = settings.pii_encryption_key
    if not secret:
        if settings.environment != "development":
            raise MissingKey("PII_ENCRYPTION_KEY must be set outside development.")
        logger.warning("PII_ENCRYPTION_KEY is not set; using the development key. Never use this with real data.")
        secret = "development-only-pii-key"
    return base64.urlsafe_b64encode(hashlib.sha256(f"pii-at-rest:{secret}".encode()).digest())


def _cipher() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_key())
    return _fernet


def check_key() -> None:
    """Called at start-up so a missing key stops the app before it serves anything."""
    _cipher()


def encrypt_json(value: dict[str, Any]) -> str:
    return _cipher().encrypt(json.dumps(value, ensure_ascii=False).encode()).decode()


def decrypt_json(token: str) -> dict[str, Any]:
    return json.loads(_cipher().decrypt(token.encode()))


def phone_digits(value: str | None) -> str:
    """A mobile number as +91XXXXXXXXXX (10 digits are taken as India); '' if it is not one."""
    d = "".join(c for c in str(value or "") if c.isdigit())
    if len(d) == 10 and d[0] in "6789":
        d = "91" + d
    elif len(d) == 11 and d.startswith("0"):
        d = "91" + d[1:]
    return "+" + d if 11 <= len(d) <= 15 else ""


def phone_hash(value: str | None) -> str | None:
    """A keyed fingerprint of a mobile number, to find rows by it without decrypting
    them. Keyed with the same secret as the encryption, so the table alone cannot be
    turned back into numbers by trying every mobile in India."""
    p = phone_digits(value)
    if not p:
        return None
    import hmac

    return hmac.new(_key(), f"phone:{p}".encode(), hashlib.sha256).hexdigest()


def phone_hint(value: str | None) -> str | None:
    p = phone_digits(value)
    return f"••••••{p[-4:]}" if p else None
