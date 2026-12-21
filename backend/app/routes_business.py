"""HTTP routes for prices, bills, customer Khata and the day summary (Phase 5).

Every bill and Khata payment is proposed first, then confirmed or cancelled:
    POST /api/bills                          -> pending bill (nothing saved yet)
    POST /api/khata/payments                 -> pending payment (nothing saved yet)
    POST /api/business/actions/{id}/confirm  -> saves it
    POST /api/business/actions/{id}/cancel   -> drops it
"""

from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from .business import Business
from .security import SHOP_AUTH
from .store import StoreError

router = APIRouter(dependencies=[SHOP_AUTH])


def get_business(request: Request) -> Business:
    """One Business per store. Rebuilt if the app's store was replaced (tests, restarts)."""
    state = request.app.state
    current = getattr(state, "business", None)
    if current is None or current.store is not state.store:
        state.business = Business(state.store)
    return state.business


def _call(biz: Business, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    with biz.store.lock:
        try:
            return fn(*args, **kwargs)
        except StoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


class BillLineIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    qty: float = Field(gt=0, le=100000)
    price: float | None = Field(default=None, ge=0, le=1000000)


class BillIn(BaseModel):
    lines: list[BillLineIn] = Field(min_length=1, max_length=50)
    discount: float = Field(default=0, ge=0, le=1000000)
    payment_mode: Literal["cash", "upi", "credit"] = "cash"
    customer_id: int | None = None
    paid: float | None = Field(default=None, ge=0, le=1000000)


class PriceIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    price: float = Field(ge=0, le=1000000)


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Customer name is required.")
        return value


class PaymentIn(BaseModel):
    customer_id: int
    amount: float = Field(gt=0, le=1000000)
    note: str | None = Field(default=None, max_length=200)


@router.get("/api/prices")
def list_prices(biz: Business = Depends(get_business)):
    return _call(biz, biz.prices)


@router.post("/api/prices")
def set_price(body: PriceIn, biz: Business = Depends(get_business)):
    return _call(biz, biz.set_price, body.product, body.price)


@router.get("/api/customers")
def list_customers(biz: Business = Depends(get_business)):
    return _call(biz, biz.customers)


@router.post("/api/customers", status_code=201)
def add_customer(body: CustomerIn, biz: Business = Depends(get_business)):
    return {"id": _call(biz, biz.add_customer, body.name, body.phone)}


@router.get("/api/customers/{customer_id}/statement")
def customer_statement(customer_id: int, biz: Business = Depends(get_business)):
    return _call(biz, biz.statement, customer_id)


@router.post("/api/bills")
def propose_bill(body: BillIn, biz: Business = Depends(get_business)):
    lines = [line.model_dump() for line in body.lines]
    action = _call(biz, biz.propose_bill, lines, body.discount, body.payment_mode,
                   body.customer_id, body.paid)
    return {"status": "awaiting_confirmation", "action": action}


@router.post("/api/khata/payments")
def propose_payment(body: PaymentIn, biz: Business = Depends(get_business)):
    action = _call(biz, biz.propose_payment, body.customer_id, body.amount, body.note)
    return {"status": "awaiting_confirmation", "action": action}


@router.post("/api/business/actions/{action_id}/confirm")
def confirm_business_action(action_id: int, biz: Business = Depends(get_business)):
    return _call(biz, biz.confirm, action_id)


@router.post("/api/business/actions/{action_id}/cancel")
def cancel_business_action(action_id: int, biz: Business = Depends(get_business)):
    return _call(biz, biz.store.cancel_action, action_id)


@router.get("/api/sales")
def list_sales(limit: int = Query(default=50, ge=1, le=500), biz: Business = Depends(get_business)):
    return _call(biz, biz.sales, limit)


@router.get("/api/sales/summary")
def sales_summary(
    day: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    biz: Business = Depends(get_business),
):
    return _call(biz, biz.day_summary, day)