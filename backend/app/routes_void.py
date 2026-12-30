"""HTTP route to propose voiding a sale.

    POST /api/sales/{id}/void -> a pending action. Stock and Khata change only after Confirm.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .business import Business
from .routes_business import _call, get_business
from .security import SHOP_AUTH

router = APIRouter(dependencies=[SHOP_AUTH])


@router.post("/api/sales/{sale_id}/void")
def propose_void(sale_id: int, biz: Business = Depends(get_business)):
    action = _call(biz, biz.propose_void_sale, sale_id)
    return {"status": "awaiting_confirmation", "action": action}