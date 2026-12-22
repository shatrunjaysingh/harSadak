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


def make_session_token(officer_id: str, version: int = 1, *, started: datetime | None = None) -> str:
    """A session lasts session_hours from sign-in at most, and ends sooner after
    idle_minutes without use: "seen" is renewed as the officer works (api/deps.py)."""
    now = datetime.now(UTC)
    started = started or now
    return jwt.encode({"sub": officer_id, "v": version, "iat": started, "seen": int(now.timestamp()),
                       "purpose": "session", "exp": started + timedelta(hours=settings.session_hours)},
                      settings.session_secret, algorithm="HS256")


def read_session_token(token: str) -> tuple[str, int, int, datetime] | None:
    """(officer id, session version, last seen epoch, started), or None if bad or expired."""
    try:
        claims = jwt.decode(token, settings.session_secret, algorithms=["HS256"])
        if claims.get("purpose", "session") != "session":
            return None
        return (claims["sub"], int(claims.get("v", 0)), int(claims.get("seen", claims["iat"])),
                datetime.fromtimestamp(int(claims["iat"]), UTC))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


def make_two_step_token(officer_id: str, version: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode({"sub": officer_id, "v": version, "purpose": "two_step",
                       "exp": now + timedelta(minutes=settings.two_step_minutes)},
                      settings.session_secret, algorithm="HS256")


def read_two_step_token(token: str) -> tuple[str, int] | None:
    try:
        claims = jwt.decode(token, settings.session_secret, algorithms=["HS256"])
        if claims.get("purpose") != "two_step":
            return None
        return claims["sub"], int(claims["v"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def ingest_token_ok(given: str) -> bool:
    return bool(given) and hmac.compare_digest(given, settings.ingest_token)
