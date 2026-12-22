"""Password rules: long rather than complicated, and never the obvious ones."""

from __future__ import annotations

import secrets

COMMON = {"password", "password1", "12345678", "123456789", "qwerty123", "iloveindia", "jharkhand", "police123",
          "traffic123", "welcome123", "admin123", "india@123"}
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class PasswordError(ValueError):
    pass


def check_strength(pw: str, username: str) -> None:
    if len(pw) < 10:
        raise PasswordError("Use at least 10 characters. A short sentence is easiest to remember.")
    if pw.lower() in COMMON or username.lower() in pw.lower():
        raise PasswordError("That password is too easy to guess.")
    if len(set(pw)) < 5:
        raise PasswordError("That password repeats too few characters.")


def temporary() -> str:
    """Given once to an administrator to hand over; must be changed at first sign-in."""
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(4))
