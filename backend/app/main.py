"""HTTP API for the Kirana voice inventory app.

Run locally:  uvicorn app.main:app --reload
Run in Docker: see docker-compose.yml

Voice flow:  POST /api/voice  ->  (answer | question | pending action)
             POST /api/actions/{id}/confirm | /edit | /cancel
Nothing changes stock until /confirm is called.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from langsmith import unit
from pydantic import BaseModel, Field, field_validator

from .parser import parse_utterance
from .store import Store, StoreError
from typing import Optional
from lang import PROMPTS


class VoiceIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    user_id: str = "default"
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
    quantity: float | None = None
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_path = os.getenv("KIRANA_DB", "data/kirana.db")
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    app.state.store = Store(db_path)
    try:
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
    allow_headers=["*"],
)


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


@app.post("/api/voice")
def voice(body: VoiceIn):
    with store().lock:
        parsed = parse_utterance(body.text, store().product_names(), body.language)
        result = _run(store().propose_from_parse, parsed)
    result["heard"] = body.text
    return result


@app.post("/api/actions/{action_id}/confirm")
def confirm(action_id: int):
    return _run(store().confirm_action, action_id)


@app.post("/api/actions/{action_id}/edit")
def edit(action_id: int, body: EditIn):
    return _run(store().edit_action, action_id, body.item_index, body.qty)


@app.post("/api/actions/{action_id}/cancel")
def cancel(action_id: int):
    return _run(store().cancel_action, action_id)


@app.get("/api/stock")
def stock():
    return _read(store().stock_report)


@app.get("/api/stock/history")
def stock_history(limit: int = Query(default=100, ge=1, le=500)):
    return _read(store().stock_history, limit)


@app.post("/api/stock/adjust")
def propose_stock_adjustment(body: StockAdjustmentIn):
    if body.quantity is None:
                return {"status": "error", "message": "Quantity is required."}
    return _run(
        store().propose_stock_adjustment,
        body.product,
        body.quantity,
        body.direction,
        body.language,
    )
    

@app.get("/api/stock/low")
def low_stock():
    return _read(store().low_stock)


@app.post("/api/orders/suggest")
def suggest_orders():
    action = _run(store().suggest_orders)
    if action is None:
        return {"status": "nothing_low", "action": None}
    return {"status": "awaiting_confirmation", "action": action}


@app.post("/api/distributors", status_code=201)
def create_distributor(body: DistributorIn):
    return {"id": _run(store().add_distributor, body.name, body.phone, body.payment_terms)}

valid_units = {"grams", "kilograms", "liters", "milliliters", "pieces", "packs", "boxes", "bottles", "cartons"}

@app.get("/api/categories")
def categories(unit: str | None = None):
    if unit in valid_units:
           return {"status": "ok", "message": "how many"}
    return _read(store().categories)

Valid_stock = {"grams", "kilograms", "liters", "milliliters", "pieces", "packs", "boxes", "bottles", "cartons"}

@app.post("/api/categories", status_code=201)
def create_category(body: CategoryIn):
    if body.unit not in Valid_stock:
        return {"status": "error", "message": "Invalid unit."}
    return {"id": _run(store().add_category, body.name, body.distributor_id)}


@app.put("/api/categories/{category_id}")
def update_category(category_id: int, body: CategoryIn):
    return _run(store().update_category, category_id, body.name, body.distributor_id)


@app.post("/api/products", status_code=201)
def create_product(body: ProductIn):
    return {"id": _run(store().add_product, body.name, body.unit, body.quantity,
                       body.reorder_level, body.distributor_id, body.category_id,
                       body.distributor_ids)}


@app.get("/api/distributors")
def distributors():
    return _read(store().distributors)


@app.get("/api/products")
def products():
    return _read(store().products)


@app.put("/api/products/{product_id}")
def update_product(product_id: int, body: ProductUpdateIn):
    return _run(
        store().update_product,
        product_id,
        body.reorder_level,
        body.distributor_id,
        body.category_id,
        body.distributor_ids,
    )


@app.get("/api/orders")
def orders():
    return _read(store().list_orders)


@app.get("/api/progress/{user_id}")
def get_progress(user_id: str):
    return _read(store().load_progress, user_id)


@app.put("/api/progress/{user_id}/{step}")
def save_progress(user_id: str, step: str, body: ProgressIn):
    _run(store().save_progress, user_id, step, body.data)
    return {"ok": True}

@app.delete("/api/progress/{user_id}/{step}")
def delete_progress(user_id: str, step: str):
    _run(store().delete_progress, user_id, step)
    return {"ok": True}