"""HTTP routes for prices, costs, bills, Khata, supplier dues, inventory settings and reports.

Every bill, Khata payment and supplier payment is proposed first, then confirmed or cancelled:
    POST /api/bills                          -> pending bill (nothing saved yet)
    POST /api/khata/payments                 -> pending payment (nothing saved yet)
    POST /api/supplier-payments              -> pending supplier payment (nothing saved yet)
    POST /api/business/actions/{id}/confirm  -> saves it (voids: owner only)
    POST /api/business/actions/{id}/cancel   -> drops it
"""

from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from . import audit
from .alerts import build_alerts
from .bill_parser import parse_bill
from .bill_reader import PhotoError, decode_base64, read_text
from .business import Business
from .purchases import confirm_business_action, propose_purchase
from .reports import stock_value
from .security import SHOP_AUTH
from .store import StoreError
from .summaries import build_summary
from .void_guard import owner_must_confirm_void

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


def _text(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value[:limit] or None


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


class CostIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    cost: float = Field(ge=0, le=1000000)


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


class SupplierPaymentIn(BaseModel):
    distributor_id: int
    amount: float = Field(gt=0, le=10000000)
    note: str | None = Field(default=None, max_length=200)


class AliasIn(BaseModel):
    alias: str = Field(min_length=1, max_length=120)
    product: str = Field(min_length=1, max_length=120)


class UnitConversionIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    from_unit: str = Field(min_length=1, max_length=30)
    factor: float = Field(gt=0, le=1000000)


class ExpiryIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    expires_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


# ----------------------------------------------------------------- prices, costs
@router.get("/api/prices")
def list_prices(biz: Business = Depends(get_business)):
    return _call(biz, biz.prices)


@router.post("/api/prices")
def set_price(body: PriceIn, biz: Business = Depends(get_business)):
    return _call(biz, biz.set_price, body.product, body.price)


@router.post("/api/costs")
def set_cost(body: CostIn, biz: Business = Depends(get_business)):
    return _call(biz, biz.set_cost, body.product, body.cost)


# ------------------------------------------------------- aliases, units, expiry
@router.get("/api/aliases")
def list_aliases(biz: Business = Depends(get_business)):
    return _call(biz, biz.store.aliases)


@router.post("/api/aliases", status_code=201)
def add_alias(body: AliasIn, biz: Business = Depends(get_business)):
    return _call(biz, biz.store.add_alias, body.alias, body.product)


@router.get("/api/unit-conversions")
def list_unit_conversions(biz: Business = Depends(get_business)):
    return _call(biz, biz.unit_conversions)


@router.post("/api/unit-conversions")
def set_unit_conversion(body: UnitConversionIn, biz: Business = Depends(get_business)):
    return _call(biz, biz.set_unit_conversion, body.product, body.from_unit, body.factor)


@router.post("/api/expiry")
def set_expiry(body: ExpiryIn, biz: Business = Depends(get_business)):
    return _call(biz, biz.set_expiry, body.product, body.expires_on)


@router.get("/api/expiry/soon")
def expiring_soon(days: int = Query(default=7, ge=0, le=365), biz: Business = Depends(get_business)):
    return _call(biz, biz.expiring, days)


# ---------------------------------------------------------------- customers, Khata
@router.get("/api/customers")
def list_customers(biz: Business = Depends(get_business)):
    return _call(biz, biz.customers)


@router.post("/api/customers", status_code=201)
def add_customer(body: CustomerIn, biz: Business = Depends(get_business)):
    return {"id": _call(biz, biz.add_customer, body.name, _text(body.phone, 40))}


@router.get("/api/customers/{customer_id}/statement")
def customer_statement(customer_id: int, biz: Business = Depends(get_business)):
    return _call(biz, biz.statement, customer_id)


@router.post("/api/khata/payments")
def propose_payment(body: PaymentIn, biz: Business = Depends(get_business)):
    action = _call(biz, biz.propose_payment, body.customer_id, body.amount, _text(body.note, 200))
    return {"status": "awaiting_confirmation", "action": action}


# ------------------------------------------------------------------ suppliers
@router.get("/api/supplier-dues")
def supplier_dues(biz: Business = Depends(get_business)):
    return _call(biz, biz.supplier_summary)


@router.post("/api/supplier-payments")
def propose_supplier_payment(body: SupplierPaymentIn, biz: Business = Depends(get_business)):
    action = _call(biz, biz.propose_supplier_payment, body.distributor_id, body.amount,
                   _text(body.note, 200))
    return {"status": "awaiting_confirmation", "action": action}


# ---------------------------------------------------------------- bills and actions
@router.post("/api/bills")
def propose_bill(body: BillIn, biz: Business = Depends(get_business)):
    lines = [line.model_dump() for line in body.lines]
    action = _call(biz, biz.propose_bill, lines, body.discount, body.payment_mode,
                   body.customer_id, body.paid)
    return {"status": "awaiting_confirmation", "action": action}


@router.post("/api/business/actions/{action_id}/confirm")
def confirm_action(action_id: int, request: Request, biz: Business = Depends(get_business)):
    owner_must_confirm_void(request, biz.store, action_id)
    return _call(biz, audit.perform, biz.store, action_id, "confirm",
                 lambda: confirm_business_action(biz, action_id))


@router.post("/api/business/actions/{action_id}/cancel")
def cancel_business_action(action_id: int, biz: Business = Depends(get_business)):
    return _call(biz, audit.perform, biz.store, action_id, "cancel",
                 lambda: biz.store.cancel_action(action_id))


# ------------------------------------------------------------------ sales, reports
@router.get("/api/sales")
def list_sales(limit: int = Query(default=50, ge=1, le=500), biz: Business = Depends(get_business)):
    return _call(biz, biz.sales, limit)


DAY_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


@router.get("/api/sales/summary")
def sales_summary(day: str | None = Query(default=None, pattern=DAY_PATTERN),
                  biz: Business = Depends(get_business)):
    return _call(biz, biz.day_summary, day)


@router.get("/api/reports/profit")
def profit_report(day: str | None = Query(default=None, pattern=DAY_PATTERN),
                  biz: Business = Depends(get_business)):
    return _call(biz, biz.profit_report, day)


@router.get("/api/reports/top-products")
def top_products(days: int = Query(default=30, ge=1, le=365),
                 limit: int = Query(default=10, ge=1, le=50),
                 biz: Business = Depends(get_business)):
    return _call(biz, biz.top_products, days, limit)


@router.get("/api/reports/slow-moving")
def slow_moving(days: int = Query(default=30, ge=1, le=365), biz: Business = Depends(get_business)):
    return _call(biz, biz.slow_moving, days)


@router.get("/api/reports/stock-value")
def stock_value_report(biz: Business = Depends(get_business)):
    return _call(biz, stock_value, biz)


@router.get("/api/alerts")
def shop_alerts(day: str | None = Query(default=None, pattern=DAY_PATTERN),
                expiry_days: int = Query(default=7, ge=0, le=365),
                biz: Business = Depends(get_business)):
    """Read-only: low stock, expiring stock, supplier dues, Khata balances and today's totals."""
    return _call(biz, build_alerts, biz, day, expiry_days)


@router.get("/api/summaries/{kind}")
def shop_summary(kind: Literal["morning", "closing"],
                 day: str | None = Query(default=None, pattern=DAY_PATTERN),
                 biz: Business = Depends(get_business)):
    """Read-only morning (yesterday's sales and attention list) or closing (today's sales and profit) summary."""
    return _call(biz, build_summary, biz, kind, day)


# ------------------------------------------------------- stock from supplier bills
class PurchaseReadIn(BaseModel):
    image_base64: str = Field(min_length=8, max_length=12_000_000)


class PurchaseLineIn(BaseModel):
    product: str = Field(min_length=1, max_length=120)
    qty: float = Field(gt=0, le=100000)
    rate: float | None = Field(default=None, ge=0, le=1000000)
    selling_price: float | None = Field(default=None, ge=0, le=1000000)
    unit: str | None = Field(default=None, max_length=30)


class PurchaseIn(BaseModel):
    lines: list[PurchaseLineIn] = Field(min_length=1, max_length=60)
    supplier: str | None = Field(default=None, max_length=120)


@router.post("/api/purchases/read")
def read_purchase_photo(body: PurchaseReadIn, biz: Business = Depends(get_business)):
    """Read a bill photo. Nothing is saved; the lines are for the user to check first."""
    try:
        text = read_text(decode_base64(body.image_base64))
    except PhotoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    names = _call(biz, biz.store.product_names)
    return {"text": text, **parse_bill(text, names)}


@router.post("/api/purchases")
def propose_purchase_route(body: PurchaseIn, biz: Business = Depends(get_business)):
    lines = [line.model_dump() for line in body.lines]
    action = _call(biz, propose_purchase, biz, lines, _text(body.supplier, 120))
    return {"status": "awaiting_confirmation", "action": action}


# ------------------------------------------------------------------ audit
@router.get("/api/audit")
def audit_log(limit: int = Query(default=100, ge=1, le=500), biz: Business = Depends(get_business)):
    return _call(biz, audit.recent, biz.store, limit)