"""Shop access token and request limits for the Kirana API.

Shop access token
    Set KIRANA_API_TOKEN to a long random value (for example `openssl rand -hex 32`).
    When it is set, every /api route except /api/health needs the header
        Authorization: Bearer <token>
    When it is NOT set, the API runs open, which is only safe on your own machine.
    The server logs a warning at startup in that case.

Request limits
    KIRANA_MAX_BODY_BYTES caps the size of any request body (default 64 KiB).

This is a single shared shop code, not per-user login. It stops strangers on the
same network from changing stock. It is not a substitute for HTTPS, and anyone who
holds the token can do everything the shop can do.
"""

from __future__ import annotations

import hmac
import os

from fastapi import Depends, HTTPException, Request

TOKEN_ENV = "KIRANA_API_TOKEN"
MAX_BODY_ENV = "KIRANA_MAX_BODY_BYTES"
DEFAULT_MAX_BODY_BYTES = 64 * 1024


def configured_token() -> str | None:
    """The shop token from the environment, or None when auth is off."""
    value = os.getenv(TOKEN_ENV, "").strip()
    return value or None


def max_body_bytes() -> int:
    raw = os.getenv(MAX_BODY_ENV, "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return DEFAULT_MAX_BODY_BYTES


def require_shop_token(request: Request) -> None:
    """FastAPI dependency. Rejects requests without the right shop token."""
    expected = configured_token()
    if expected is None:
        return  # auth is off; startup logs a warning
    scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(
        supplied.strip().encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(
            status_code=401,
            detail="The shop access code is missing or wrong.",
            headers={"WWW-Authenticate": "Bearer"},
        )


SHOP_AUTH = Depends(require_shop_token)