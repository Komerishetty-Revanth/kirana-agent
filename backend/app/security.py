"""Access control and request limits for the Kirana API.

Who may call the /api routes (except /api/health and /api/auth/*):

Shop accounts (normal use)
    Create an account on the server: `python -m app.auth create-user <name>`.
    When any account exists, every protected route needs a signed-in session:
        Authorization: Bearer <session token>
    The app gets the token from POST /api/auth/login.

Shop code (optional)
    Set KIRANA_API_TOKEN to a long random value (for example `openssl rand -hex 32`).
    It also works as a Bearer token. It is meant for scripts and quick tests;
    people should sign in with their own account.

Open mode
    With no accounts and no KIRANA_API_TOKEN, the API runs open. That is only safe on
    your own machine, and the server logs a warning at startup.

Request limits
    KIRANA_MAX_BODY_BYTES caps the size of any request body (default 64 KiB).

Accounts give each person their own sign-in. This is still not a substitute for
HTTPS on a shared network, and any signed-in user can do everything the shop can do.
"""

from __future__ import annotations

import hmac
import os

from fastapi import Depends, HTTPException, Request

from .routes_auth import accounts_for, bearer_token

TOKEN_ENV = "KIRANA_API_TOKEN"
MAX_BODY_ENV = "KIRANA_MAX_BODY_BYTES"
DEFAULT_MAX_BODY_BYTES = 64 * 1024


def configured_token() -> str | None:
    """The shop code from the environment, or None when it is not set."""
    value = os.getenv(TOKEN_ENV, "").strip()
    return value or None


def max_body_bytes() -> int:
    raw = os.getenv(MAX_BODY_ENV, "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return DEFAULT_MAX_BODY_BYTES


def _refuse() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Please sign in to continue.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_shop_token(request: Request) -> None:
    """FastAPI dependency. Accepts a signed-in session or the shop code; refuses the rest."""
    expected = configured_token()
    accounts = accounts_for(request)
    accounts_exist = accounts.has_users()
    if expected is None and not accounts_exist:
        return  # open mode; startup logs a warning

    supplied = bearer_token(request)
    if not supplied:
        raise _refuse()
    if expected is not None and hmac.compare_digest(
        supplied.encode("utf-8"), expected.encode("utf-8")
    ):
        return
    if accounts_exist and accounts.user_for_token(supplied) is not None:
        return
    raise _refuse()


SHOP_AUTH = Depends(require_shop_token)