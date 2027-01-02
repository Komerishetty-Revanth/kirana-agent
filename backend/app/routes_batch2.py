"""HTTP routes for bill receipts, shop expenses and Khata payment reminders.

    GET  /api/sales/{id}/receipt                  -> plain-text receipt for one bill
    POST /api/expenses                            -> pending expense (nothing saved yet)
    POST /api/expenses/actions/{id}/confirm       -> saves the expense
    POST /api/business/actions/{id}/cancel        -> drops a pending expense (existing route)
    GET  /api/expenses?day=YYYY-MM-DD             -> that day's expenses and total
    GET  /api/khata/reminders?min_days=N&lang=en  -> customers who owe money, with prepared messages
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from . import audit
from .business import Business
from .expenses import Expenses
from .khata_reminders import due_reminders
from .receipts import receipt_text
from .routes_business import DAY_PATTERN, _call, get_business
from .security import SHOP_AUTH

router = APIRouter(dependencies=[SHOP_AUTH])


def get_expenses(request: Request, biz: Business = Depends(get_business)) -> Expenses:
    """One Expenses helper per store, rebuilt if the app's store was replaced."""
    state = request.app.state
    current = getattr(state, "expenses", None)
    if current is None or current.store is not state.store:
        state.expenses = Expenses(biz)
    return state.expenses


class ExpenseIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    amount: float = Field(gt=0, le=10000000)
    expense_on: str | None = Field(default=None, pattern=DAY_PATTERN)
    note: str | None = Field(default=None, max_length=200)


@router.get("/api/sales/{sale_id}/receipt", response_class=PlainTextResponse)
def bill_receipt(sale_id: int, biz: Business = Depends(get_business)):
    return PlainTextResponse(_call(biz, receipt_text, biz, sale_id))


@router.post("/api/expenses")
def propose_expense(body: ExpenseIn, exp: Expenses = Depends(get_expenses)):
    action = _call(exp.biz, exp.propose, body.category, body.amount, body.expense_on, body.note)
    return {"status": "awaiting_confirmation", "action": action}


@router.post("/api/expenses/actions/{action_id}/confirm")
def confirm_expense(action_id: int, exp: Expenses = Depends(get_expenses)):
    return _call(exp.biz, audit.perform, exp.store, action_id, "confirm",
                 lambda: exp.confirm(action_id))


@router.get("/api/expenses")
def list_expenses(day: str | None = Query(default=None, pattern=DAY_PATTERN),
                  exp: Expenses = Depends(get_expenses)):
    return _call(exp.biz, exp.for_day, day)


@router.get("/api/khata/reminders")
def khata_reminders(min_days: int = Query(default=0, ge=0, le=3650),
                    lang: Literal["en", "hi", "te"] = "en",
                    biz: Business = Depends(get_business)):
    return _call(biz, due_reminders, biz, min_days, lang)