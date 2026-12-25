"""Shop accounts and login sessions.

Create an account on the server (never over the network):

    docker compose exec backend python -m app.auth create-user owner
    python -m app.auth create-user owner        # when running locally

You are asked for a password twice. Passwords are stored only as salted
PBKDF2-SHA256 hashes.

Sessions
    POST /api/auth/login returns a random session token. The app sends it as
        Authorization: Bearer <token>
    Only a SHA-256 hash of the token is stored. A session lasts SESSION_HOURS and
    ends early on logout.

Lockout
    After MAX_FAILED_LOGINS wrong passwords for one username, that username is
    refused for LOCKOUT_SECONDS. The counter is kept in memory, so a restart clears it.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any

from .store import Store

PBKDF2_ITERATIONS = 310_000
SESSION_HOURS = 12
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 15 * 60
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 200
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,40}$")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"

SCHEMA = """
CREATE TABLE IF NOT EXISTS shop_users (
    id            INTEGER PRIMARY KEY,
    username      TEXT UNIQUE NOT NULL COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
CREATE TABLE IF NOT EXISTS login_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES shop_users(id),
    expires_at TEXT NOT NULL
);
"""

# Used so a wrong username takes as long to refuse as a wrong password.
_DUMMY_HASH = None


class AuthError(ValueError):
    """A login or account problem that is safe to show to the user."""


class LockedOut(AuthError):
    """Too many wrong passwords for this username."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def _expiry() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).strftime(TIME_FORMAT)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_hex(16))
    return _DUMMY_HASH


class Accounts:
    """Accounts and sessions that live in the same SQLite file as the shop data."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self._failures: dict[str, tuple[int, float]] = {}
        self._failures_lock = Lock()
        with store.lock:
            store.conn.executescript(SCHEMA)
            store.conn.commit()

    # ------------------------------------------------------------ accounts
    def has_users(self) -> bool:
        with self.store.lock:
            row = self.store.conn.execute("SELECT 1 FROM shop_users LIMIT 1").fetchone()
        return row is not None

    def create_user(self, username: str, password: str) -> int:
        username = (username or "").strip()
        if not USERNAME_PATTERN.match(username):
            raise AuthError(
                "Use 3 to 40 letters, numbers, dots, dashes or underscores for the username."
            )
        if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
            raise AuthError(
                f"The password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
            )
        with self.store.lock:
            try:
                cursor = self.store.conn.execute(
                    "INSERT INTO shop_users (username, password_hash) VALUES (?, ?)",
                    (username, hash_password(password)),
                )
            except sqlite3.IntegrityError as exc:
                raise AuthError("That username is already taken.") from exc
            self.store.conn.commit()
            return int(cursor.lastrowid)

    # ------------------------------------------------------------ login
    def login(self, username: str, password: str) -> str:
        """Check the password and return a new session token. Raises AuthError."""
        key = (username or "").strip().lower()
        if self._is_locked(key):
            raise LockedOut("Too many wrong tries. Wait 15 minutes and try again.")

        with self.store.lock:
            row = self.store.conn.execute(
                "SELECT id, password_hash FROM shop_users WHERE username = ?", (username.strip(),)
            ).fetchone()
        stored = row["password_hash"] if row else _dummy_hash()
        ok = verify_password(password, stored) and row is not None
        if not ok:
            self._record_failure(key)
            raise AuthError("Wrong username or password.")

        self._clear_failures(key)
        token = secrets.token_urlsafe(32)
        with self.store.lock:
            conn = self.store.conn
            conn.execute("DELETE FROM login_sessions WHERE expires_at <= ?", (_now(),))
            conn.execute(
                "INSERT INTO login_sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (_token_hash(token), row["id"], _expiry()),
            )
            conn.commit()
        return token

    def user_for_token(self, token: str) -> dict[str, Any] | None:
        """The signed-in user for this token, or None if it is missing, wrong or expired."""
        if not token:
            return None
        with self.store.lock:
            row = self.store.conn.execute(
                """
                SELECT u.id, u.username
                FROM login_sessions s JOIN shop_users u ON u.id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ?
                """,
                (_token_hash(token), _now()),
            ).fetchone()
        return {"id": row["id"], "username": row["username"]} if row else None

    def logout(self, token: str) -> None:
        if not token:
            return
        with self.store.lock:
            self.store.conn.execute(
                "DELETE FROM login_sessions WHERE token_hash = ?", (_token_hash(token),)
            )
            self.store.conn.commit()

    # ------------------------------------------------------------ lockout
    def _is_locked(self, key: str) -> bool:
        with self._failures_lock:
            entry = self._failures.get(key)
            if entry is None:
                return False
            count, since = entry
            if time.monotonic() - since > LOCKOUT_SECONDS:
                del self._failures[key]
                return False
            return count >= MAX_FAILED_LOGINS

    def _record_failure(self, key: str) -> None:
        with self._failures_lock:
            entry = self._failures.get(key)
            if entry is None or time.monotonic() - entry[1] > LOCKOUT_SECONDS:
                self._failures[key] = (1, time.monotonic())
            else:
                self._failures[key] = (entry[0] + 1, entry[1])

    def _clear_failures(self, key: str) -> None:
        with self._failures_lock:
            self._failures.pop(key, None)


# ---------------------------------------------------------------- command line
def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user", help="create a shop account")
    create.add_argument("username", help="3 to 40 letters, numbers, dots, dashes or underscores")
    args = parser.parse_args(argv)

    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        print("The passwords do not match. Nothing was created.")
        return 1

    db_path = os.getenv("KIRANA_DB", "data/kirana.db")
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    store = Store(db_path)
    try:
        Accounts(store).create_user(args.username, password)
    except AuthError as exc:
        print(exc)
        return 1
    finally:
        store.conn.close()
    print(f"Created account '{args.username.strip()}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))