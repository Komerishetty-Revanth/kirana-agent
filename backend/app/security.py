"""Access control and request limits for the Kirana API.

Who may call the /api routes (except /api/health and /api/auth/login|logout):

Shop accounts (normal use)
    Create an account on the server: `python -m app.auth create-user <name>`.
    When any account exists, every protected route needs a signed-in session:
        Authorization: Bearer <session token>
    The app gets the token from POST /api/auth/login.

Roles
    owner  - everything, including accounts, backups, voids and deletions.
    staff  - day-to-day work only. Owner-only routes answer 403.
    SHOP_AUTH lets any signed-in person in. OWNER_ONLY lets only the owner in (see routes_auth).

Shop code (optional)
    Set KIRANA_API_TOKEN to a long random value (for example `openssl rand -hex 32`).
    It also works as a Bearer token, and acts as the owner. It is meant for scripts and
    quick tests; people should sign in with their own account.

Open mode
    With no accounts and no KIRANA_API_TOKEN, the API runs open. That is only safe on
    your own machine, and the server refuses to start on a network address in this mode.

Request limits
    KIRANA_MAX_BODY_BYTES caps the size of any request body (default 64 KiB).

Accounts give each person their own sign-in. This is still not a substitute for
HTTPS on a shared network.
"""

from __future__ import annotations

import os

from fastapi import Depends, Request

from .auth import TOKEN_ENV, configured_token  # noqa: F401  (configured_token is re-exported)
from .routes_auth import current_user

MAX_BODY_ENV = "KIRANA_MAX_BODY_BYTES"
DEFAULT_MAX_BODY_BYTES = 64 * 1024


def max_body_bytes() -> int:
    raw = os.getenv(MAX_BODY_ENV, "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return DEFAULT_MAX_BODY_BYTES


def require_shop_token(request: Request) -> None:
    """FastAPI dependency. Any signed-in person, or the shop code. Refuses everyone else."""
    current_user(request)


SHOP_AUTH = Depends(require_shop_token)