"""Officer passwords and sessions, and the vision service's ingest token.

Passwords are hashed with scrypt. A session is a signed token in an HttpOnly cookie,
so scripts on the page cannot read it.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta

import jwt

from app.config import settings

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                              dklen=32)
    except ValueError:
        return False
    return hmac.compare_digest(test.hex(), dk)


def make_session_token(officer_id: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode({"sub": officer_id, "iat": now, "exp": now + timedelta(hours=settings.session_hours)},
                      settings.session_secret, algorithm="HS256")


def read_session_token(token: str) -> str | None:
    try:
        return jwt.decode(token, settings.session_secret, algorithms=["HS256"])["sub"]
    except (jwt.PyJWTError, KeyError):
        return None


def ingest_token_ok(given: str) -> bool:
    return bool(given) and hmac.compare_digest(given, settings.ingest_token)
