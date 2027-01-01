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
    GET   /api/auth/audit?limit=100        -> account changes, newest first

Every account change is written to the account log, done or refused. Passwords never are.

Login and logout are open on purpose: they are how a user gets a token. Accounts are
first created on the server with `python -m app.auth create-user <name>`.

The current caller is worked out here, so the other route modules can depend on
SHOP_AUTH (any signed-in person) or OWNER_ONLY (the owner only).
"""

from __future__ import annotations

import hmac
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .audit import record_account_change, recent_account_changes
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
# Same check as OWNER_ONLY, but the route also gets the caller, for the account log.
OWNER_USER = Depends(require_owner)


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


def _audited(
    request: Request,
    actor: dict,
    action: str,
    target_id: int | None,
    target_name: str | None,
    change: Callable[[], Any],
    detail_of: Callable[[Any], str | None] | None = None,
) -> Any:
    """Run one account change and record it.

    A refusal is recorded with its reason and answered with its status code: not found is 404,
    any other refusal is 400. A success is recorded with the detail, if one is given."""
    store = request.app.state.store
    try:
        result = change()
    except AccountNotFound as exc:
        record_account_change(store, actor, action, target_id, target_name, "refused", str(exc))
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AuthError as exc:
        record_account_change(store, actor, action, target_id, target_name, "refused", str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    detail = detail_of(result) if detail_of else None
    record_account_change(store, actor, action, target_id, target_name, "done", detail)
    return result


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


@router.post("/users", status_code=201)
def create_account(body: NewUserIn, request: Request, actor: dict = OWNER_USER):
    accounts = accounts_for(request)
    user_id = _audited(
        request,
        actor,
        "create",
        None,
        body.username.strip(),
        lambda: accounts.create_user(body.username, body.password, body.role),
        lambda new_id: f"Account {new_id} created as {body.role}.",
    )
    return _user_or_404(accounts, user_id)


@router.patch("/users/{user_id}")
def change_account(user_id: int, body: UserChangeIn, request: Request, actor: dict = OWNER_USER):
    if body.role is None and body.disabled is None:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    accounts = accounts_for(request)
    before = accounts.get_user(user_id)
    name = before["username"] if before else None
    if body.role is not None:
        old_role = before["role"] if before else None
        _audited(
            request,
            actor,
            "role",
            user_id,
            name,
            lambda: accounts.set_role(user_id, body.role),
            lambda _: f"{old_role} -> {body.role}",
        )
    if body.disabled is not None:
        _audited(
            request,
            actor,
            "turn_off" if body.disabled else "turn_on",
            user_id,
            name,
            lambda: accounts.set_disabled(user_id, body.disabled),
            lambda _: "Signed out everywhere." if body.disabled else None,
        )
    return _user_or_404(accounts, user_id)


@router.post("/users/{user_id}/password")
def reset_password(user_id: int, body: PasswordIn, request: Request, actor: dict = OWNER_USER):
    accounts = accounts_for(request)
    target = accounts.get_user(user_id)
    _audited(
        request,
        actor,
        "password",
        user_id,
        target["username"] if target else None,
        lambda: accounts.reset_password(user_id, body.password),
        lambda _: "Password changed. Signed out everywhere.",
    )
    return {"ok": True}


@router.get("/audit", dependencies=[OWNER_ONLY])
def account_audit(request: Request, limit: int = Query(default=100, ge=1, le=500)):
    return recent_account_changes(request.app.state.store, limit)