"""HTTP routes to propose voiding a sale, a Khata payment or a purchase.

    POST /api/sales/{id}/void              -> a pending action            (owner only)
    POST /api/khata/entries/{id}/void      -> a pending action            (owner only)
    POST /api/purchases/{id}/void          -> a pending action            (owner only)
    GET  /api/purchases/recent             -> the latest purchases, newest first

Stock and Khata change only after Confirm.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from .business import Business
from .purchases import list_purchases, propose_void_purchase
from .routes_auth import OWNER_ONLY
from .routes_business import _call, get_business
from .security import SHOP_AUTH

router = APIRouter()


@router.post("/api/sales/{sale_id}/void", dependencies=[OWNER_ONLY])
def propose_void(sale_id: int, biz: Business = Depends(get_business)):
    action = _call(biz, biz.propose_void_sale, sale_id)
    return {"status": "awaiting_confirmation", "action": action}


@router.post("/api/khata/entries/{entry_id}/void", dependencies=[OWNER_ONLY])
def propose_void_khata_payment(entry_id: int, biz: Business = Depends(get_business)):
    action = _call(biz, biz.propose_void_khata_payment, entry_id)
    return {"status": "awaiting_confirmation", "action": action}


@router.post("/api/purchases/{purchase_id}/void", dependencies=[OWNER_ONLY])
def propose_void_purchase_route(purchase_id: int, biz: Business = Depends(get_business)):
    action = _call(biz, propose_void_purchase, biz, purchase_id)
    return {"status": "awaiting_confirmation", "action": action}


@router.get("/api/purchases/recent", dependencies=[SHOP_AUTH])
def recent_purchases(limit: int = Query(default=20, ge=1, le=100), biz: Business = Depends(get_business)):
    return _call(biz, list_purchases, biz, limit)