"""Password hashing and session tokens."""

import hashlib
import hmac
import secrets
import time
from typing import Annotated

from pydantic import StringConstraints

from .db import Db

SESSION_SECONDS = 12 * 60 * 60
MIN_PASSWORD = 12
NewPassword = Annotated[str, StringConstraints(min_length=MIN_PASSWORD, max_length=200)]

_N, _R, _P = 2**15, 8, 1


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    actual = _scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, bytes.fromhex(digest))


# Checked when the username is unknown, so both failures take the same time.
DUMMY_HASH = hash_password(secrets.token_hex(16))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Db, user_id: str) -> str:
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    db.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
        (_token_hash(token), user_id, now + SESSION_SECONDS),
    )
    return token


def session_user(db: Db, token: str):
    return db.one(
        """SELECT u.*, r.name AS role FROM sessions s
           JOIN users u ON u.id = s.user_id JOIN roles r ON r.id = u.role_id
           WHERE s.token_hash = ? AND s.expires_at > ?""",
        (_token_hash(token), int(time.time())),
    )


def end_session(db: Db, token: str) -> None:
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def end_all_sessions(db: Db, user_id: str) -> None:
    db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
