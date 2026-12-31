"""HTTP routes for signing in, signing out, and managing accounts.

Sign-in and account routes:
    POST /api/auth/login                   {username, password} -> {token, user}
    POST /api/auth/logout                  (Bearer token)        -> {ok}
    GET  /api/auth/me                      (Bearer token)        -> {id, username}
    GET  /api/auth/role                    (Bearer token)        -> {id, username, role}

Owner-only account management:
    GET   /api/auth/users                  -> every account, without passwords
    POST  /api/auth/users                  {username, password, role} -> the new account
    PATCH /api/auth/users/{id}             {role?, disabled?}         -> the changed account
    POST  /api/auth/users/{id}/password    {password}                 -> {ok}

Login and logout are open on purpose: they are how a user gets a token. Accounts are
first created on the server with `python -m app.auth create-user <name>`.

The current caller is worked out here, so the other route modules can depend on
SHOP_AUTH (any signed-in person) or OWNER_ONLY (the owner only).
"""

from __future__ import annotations

import hmac
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import Accounts, AccountNotFound, AuthError, LockedOut, configured_token

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Used when no accounts exist and no shop code is set (open mode), and when the shop code is used.
OPEN_PRINCIPAL = {"id": None, "username": "open", "role": "owner"}
SHOP_CODE_PRINCIPAL = {"id": None, "username": "shop-code", "role": "owner"}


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


def _refuse() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Please sign in to continue.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def current_user(request: Request) -> dict:
    """Who is calling. Raises 401 when no valid sign-in or shop code is given."""
    expected = configured_token()
    accounts = accounts_for(request)
    accounts_exist = accounts.has_users()
    if expected is None and not accounts_exist:
        return dict(OPEN_PRINCIPAL)  # open mode; startup logs a warning

    supplied = bearer_token(request)
    if not supplied:
        raise _refuse()
    if expected is not None and hmac.compare_digest(
        supplied.encode("utf-8"), expected.encode("utf-8")
    ):
        return dict(SHOP_CODE_PRINCIPAL)
    if accounts_exist:
        user = accounts.user_with_role_for_token(supplied)
        if user is not None:
            return user
    raise _refuse()


def require_owner(request: Request) -> dict:
    """Signed in as the owner (or with the shop code). Anyone else gets 403."""
    user = current_user(request)
    if user["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only the owner can do this.")
    return user


OWNER_ONLY = Depends(require_owner)


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


class NewUserIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)
    role: Literal["owner", "staff"] = "staff"


class UserChangeIn(BaseModel):
    role: Literal["owner", "staff"] | None = None
    disabled: bool | None = None


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


def _admin_call(fn, *args):
    """Run an account change. Not found is 404; a refused change is 400 with the reason."""
    try:
        return fn(*args)
    except AccountNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _user_or_404(accounts: Accounts, user_id: int) -> dict:
    user = accounts.get_user(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="No such account.")
    return user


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


@router.get("/role")
def my_role(user: dict = Depends(current_user)):
    return {"id": user["id"], "username": user["username"], "role": user["role"]}


@router.get("/users", dependencies=[OWNER_ONLY])
def list_users(request: Request):
    return accounts_for(request).list_users()


@router.post("/users", status_code=201, dependencies=[OWNER_ONLY])
def create_account(body: NewUserIn, request: Request):
    accounts = accounts_for(request)
    user_id = _admin_call(accounts.create_user, body.username, body.password, body.role)
    return _user_or_404(accounts, user_id)


@router.patch("/users/{user_id}", dependencies=[OWNER_ONLY])
def change_account(user_id: int, body: UserChangeIn, request: Request):
    if body.role is None and body.disabled is None:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    accounts = accounts_for(request)
    if body.role is not None:
        _admin_call(accounts.set_role, user_id, body.role)
    if body.disabled is not None:
        _admin_call(accounts.set_disabled, user_id, body.disabled)
    return _user_or_404(accounts, user_id)


@router.post("/users/{user_id}/password", dependencies=[OWNER_ONLY])
def reset_password(user_id: int, body: PasswordIn, request: Request):
    _admin_call(accounts_for(request).reset_password, user_id, body.password)
    return {"ok": True}