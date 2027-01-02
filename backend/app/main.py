"""HTTP API for the Kirana voice inventory app.

Run locally:  uvicorn app.main:app --reload
Run in Docker: see docker-compose.yml

Voice flow:  POST /api/voice  ->  (answer | question | pending action)
             POST /api/actions/{id}/confirm | /edit | /cancel
Nothing changes stock until /confirm is called.

Access: shop staff sign in (POST /api/auth/login) with an account created by
`python -m app.auth create-user <name>`. Every /api route then needs the session
token, except /api/health and /api/auth/*. See app/security.py.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from . import audit
from .auth import Accounts
from .bill_reader import PHOTO_READ_PATH, REQUEST_LIMIT
from .parser import parse_utterance
from .purchases import confirm_business_action
from .routes_profile import router as profile_router
from .routes_reminders import router as reminders_router
from .routes_auth import current_user
from .routes_auth import router as auth_router
from .routes_business import get_business
from .routes_business import router as business_router
from .voice_business import BUSINESS_KINDS, handle_business_voice
from .voice_context import context_key, run_turn
from .security import SHOP_AUTH, configured_token, max_body_bytes
from .store import Store, StoreError
from .routes_backup import router as backup_router
from .void_guard import owner_must_confirm_void
from .routes_void import router as void_router
from .routes_batch2 import router as batch2_router

log = logging.getLogger("kirana.api")

MAX_PROGRESS_BYTES = 20_000
USER_ID_PATTERN = r"^[A-Za-z0-9_.-]{1,64}$"


class VoiceIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    user_id: str = Field(default="default", pattern=USER_ID_PATTERN)
    language: Literal["en", "hi", "te"] | None = None

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Say or type a request.")
        return value


class EditIn(BaseModel):
    item_index: int = Field(default=0, ge=0)
    qty: float = Field(gt=0, le=100000)


class StockAdjustmentIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    quantity: float = Field(gt=0, le=100000)
    direction: Literal["add", "remove"]
    language: Literal["en", "hi", "te"] = "en"

    @field_validator("product")
    @classmethod
    def strip_product(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Product name is required.")
        return value


class DistributorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    payment_terms: str | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Distributor name is required.")
        return value


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    distributor_id: int | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Category name is required.")
        return value


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    unit: str = Field(default="piece", min_length=1, max_length=30)
    quantity: float = Field(default=0, ge=0)
    reorder_level: float = Field(default=0, ge=0)
    distributor_id: int | None = None
    category_id: int | None = None
    distributor_ids: list[int] | None = None

    @field_validator("name", "unit")
    @classmethod
    def strip_product_fields(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Product name and unit are required.")
        return value


class ProductUpdateIn(BaseModel):
    reorder_level: float = Field(ge=0)
    distributor_id: int | None = None
    category_id: int | None = None
    distributor_ids: list[int] | None = None


class ProgressIn(BaseModel):
    data: dict[str, Any]

    @field_validator("data")
    @classmethod
    def limit_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
        if size > MAX_PROGRESS_BYTES:
            raise ValueError("Saved progress is too large.")
        return value


UserIdPath = Path(min_length=1, max_length=64, pattern=USER_ID_PATTERN)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_path = os.getenv("KIRANA_DB", "data/kirana.db")
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    app.state.store = Store(db_path)
    try:
        app.state.accounts = Accounts(app.state.store)
        if configured_token() is None and not app.state.accounts.has_users():
            host_bind = os.getenv("HOST_BIND", "127.0.0.1").strip().lower()
            if host_bind not in {"127.0.0.1", "localhost", "::1"}:
                raise RuntimeError(
                    "Create a shop account (python -m app.auth create-user owner) or set "
                    "KIRANA_API_TOKEN before HOST_BIND exposes the API beyond loopback."
                )
            log.warning(
                "No shop account and no KIRANA_API_TOKEN: the API is open to anyone who can "
                "reach it. Run `python -m app.auth create-user <name>` before sharing the network."
            )
        yield
    finally:
        app.state.store.conn.close()


app = FastAPI(title="Kirana Voice Inventory", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ],
    allow_methods=["*"],
    allow_headers=["*", "Authorization"],
)

# Every route below needs a signed-in session (or the shop code) once accounts exist.
api = APIRouter(dependencies=[SHOP_AUTH])


class _BodyTooLarge(Exception):
    """Raised inside the request stream when a body passes its size limit."""


class BodySizeLimit:
    """Pure ASGI middleware that caps the request body.

    The Content-Length header is checked first, so most oversized requests are
    refused before any body is read. The bytes actually received are also
    counted, so chunked uploads with no Content-Length are capped too.
    """

    def __init__(self, asgi_app):
        self.app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        limit = REQUEST_LIMIT if path == PHOTO_READ_PATH else max_body_bytes()
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length", b"").decode("latin-1").strip()
        response_started = False

        async def refuse():
            response = JSONResponse(
                status_code=413,
                content={"detail": "That request is too large."},
            )
            await response(scope, receive, send)

        if declared.isdigit() and int(declared) > limit:
            await refuse()
            return

        received = 0
        too_large = False

        async def counting_receive():
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    raise _BodyTooLarge()
            return message

        async def track_send(message):
            nonlocal response_started
            # FastAPI turns a failed body read into its own 400. Once the body is
            # known to be too large, that response is dropped and replaced by the 413.
            if too_large and not response_started:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, track_send)
        except _BodyTooLarge:
            pass
        if too_large and not response_started:
            await refuse()


app.add_middleware(BodySizeLimit)


def store() -> Store:
    return app.state.store


@app.get("/", include_in_schema=False)
def root():
    return {
        "name": app.title,
        "description": "Kirana Voice Inventory API",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "health": "/api/health",
    }


def _run(fn, *args, **kwargs):
    with store().lock:
        try:
            return fn(*args, **kwargs)
        except StoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="A record with the same unique value already exists.",
            ) from exc


def _read(fn, *args, **kwargs):
    with store().lock:
        return fn(*args, **kwargs)


@app.get("/api/health")
def health():
    return {"ok": True}


@api.post("/api/voice")
def voice(body: VoiceIn, request: Request):
    biz = get_business(request)
    key = context_key(current_user(request))

    def base(text: str, language: str | None) -> dict[str, Any]:
        handled = handle_business_voice(biz, text, language)
        if handled is not None:
            return handled
        parsed = parse_utterance(text, store().product_names(), language)
        return _run(store().propose_from_parse, parsed)

    with store().lock:
        result = run_turn(
            biz, key, body.text, body.language, base,
            # Same functions as the buttons, so the owner check for voids and the audit log apply.
            confirm_fn=lambda action_id: confirm(action_id, request),
            cancel_fn=lambda action_id: cancel(action_id),
            customer_names=[row["name"] for row in biz.customers()],
        )
    result["heard"] = body.text
    return result


def _confirm_any(request: Request, action_id: int) -> Any:
    kind = store().get_action(action_id)["kind"]
    if kind in BUSINESS_KINDS:
        return confirm_business_action(get_business(request), action_id)
    return store().confirm_action(action_id)


@api.post("/api/actions/{action_id}/confirm")
def confirm(action_id: int, request: Request):
    owner_must_confirm_void(request, store(), action_id)
    return _run(audit.perform, store(), action_id, "confirm",
                lambda: _confirm_any(request, action_id))


@api.post("/api/actions/{action_id}/edit")
def edit(action_id: int, body: EditIn):
    kind = _run(store().get_action, action_id)["kind"]
    if kind in BUSINESS_KINDS:
        raise HTTPException(status_code=400, detail="Cancel this and say it again to change it.")
    return _run(store().edit_action, action_id, body.item_index, body.qty)


@api.post("/api/actions/{action_id}/cancel")
def cancel(action_id: int):
    return _run(audit.perform, store(), action_id, "cancel",
                lambda: store().cancel_action(action_id))


@api.get("/api/stock")
def stock():
    return _read(store().stock_report)


@api.get("/api/stock/history")
def stock_history(limit: int = Query(default=100, ge=1, le=500)):
    return _read(store().stock_history, limit)


@api.post("/api/stock/adjust")
def propose_stock_adjustment(body: StockAdjustmentIn):
    return _run(
        store().propose_stock_adjustment,
        body.product,
        body.quantity,
        body.direction,
        body.language,
    )


@api.get("/api/stock/low")
def low_stock():
    return _read(store().low_stock)


@api.post("/api/orders/suggest")
def suggest_orders():
    action = _run(store().suggest_orders)
    if action is None:
        return {"status": "nothing_low", "action": None}
    return {"status": "awaiting_confirmation", "action": action}


@api.post("/api/distributors", status_code=201)
def create_distributor(body: DistributorIn):
    return {"id": _run(store().add_distributor, body.name, body.phone, body.payment_terms)}


@api.get("/api/categories")
def categories():
    return _read(store().categories)


@api.post("/api/categories", status_code=201)
def create_category(body: CategoryIn):
    return {"id": _run(store().add_category, body.name, body.distributor_id)}


@api.put("/api/categories/{category_id}")
def update_category(category_id: int, body: CategoryIn):
    return _run(store().update_category, category_id, body.name, body.distributor_id)


@api.post("/api/products", status_code=201)
def create_product(body: ProductIn):
    return {"id": _run(store().add_product, body.name, body.unit, body.quantity,
                       body.reorder_level, body.distributor_id, body.category_id,
                       body.distributor_ids)}


@api.get("/api/distributors")
def distributors():
    return _read(store().distributors)


@api.get("/api/products")
def products():
    return _read(store().products)


@api.put("/api/products/{product_id}")
def update_product(product_id: int, body: ProductUpdateIn):
    return _run(
        store().update_product,
        product_id,
        body.reorder_level,
        body.distributor_id,
        body.category_id,
        body.distributor_ids,
    )


@api.get("/api/orders")
def orders():
    return _read(store().list_orders)


@api.get("/api/progress/{user_id}")
def get_progress(user_id: str = UserIdPath):
    return _read(store().load_progress, user_id)


@api.put("/api/progress/{user_id}/{step}")
def save_progress(body: ProgressIn, user_id: str = UserIdPath, step: str = Path(max_length=40)):
    _run(store().save_progress, user_id, step, body.data)
    return {"ok": True}


@api.delete("/api/progress/{user_id}/{step}")
def delete_progress(user_id: str = UserIdPath, step: str = Path(max_length=40)):
    _run(store().delete_progress, user_id, step)
    return {"ok": True}


app.include_router(auth_router)
app.include_router(api)
app.include_router(business_router)
app.include_router(profile_router)
app.include_router(reminders_router)
app.include_router(backup_router)
app.include_router(void_router)
app.include_router(batch2_router)