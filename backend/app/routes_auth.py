"""HTTP routes for signing in and out.

    POST /api/auth/login    {username, password} -> {token, user}
    POST /api/auth/logout   (Bearer token)        -> {ok}
    GET  /api/auth/me       (Bearer token)        -> {id, username}

These routes are open on purpose: they are how a user gets a token. Accounts are
created on the server with `python -m app.auth create-user <name>`.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import Accounts, AuthError, LockedOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


def accounts_for(request: Request) -> Accounts:
    """One Accounts object per store. Rebuilt if the app's store was replaced (tests, restarts)."""
    state = request.app.state
    current = getattr(state, "accounts", None)
    if current is None or current.store is not state.store:
        state.accounts = Accounts(state.store)
    return state.accounts


def bearer_token(request: Request) -> str:
    scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
    return supplied.strip() if scheme.lower() == "bearer" else ""


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(body: LoginIn, request: Request):
    accounts = accounts_for(request)
    try:
        token = accounts.login(body.username, body.password)
    except LockedOut as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"token": token, "user": accounts.user_for_token(token)}


@router.post("/logout")
def logout(request: Request):
    accounts_for(request).logout(bearer_token(request))
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    user = accounts_for(request).user_for_token(bearer_token(request))
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Please sign in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user