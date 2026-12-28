"""HTTP routes for manual reminders.

    GET  /api/reminders?day=YYYY-MM-DD   -> open reminders, earliest first
    POST /api/reminders                  -> add a reminder (saved at once, changes no stock or money)
    POST /api/reminders/{id}/done        -> mark a reminder done
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from .business import Business, _today_ist
from .reminders import MAX_TEXT, add_reminder, complete_reminder, open_reminders
from .routes_business import DAY_PATTERN, _call, get_business
from .security import SHOP_AUTH
from .store import StoreError

router = APIRouter(dependencies=[SHOP_AUTH])


class ReminderIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    due_on: str = Field(pattern=DAY_PATTERN)


@router.get("/api/reminders")
def list_reminders(day: str | None = Query(default=None, pattern=DAY_PATTERN),
                   biz: Business = Depends(get_business)):
    today = day or _today_ist().isoformat()
    return {"day": today, "reminders": _call(biz, open_reminders, biz.store, today)}


@router.post("/api/reminders", status_code=201)
def create_reminder(body: ReminderIn, biz: Business = Depends(get_business)):
    return _call(biz, add_reminder, biz.store, body.text, body.due_on)


@router.post("/api/reminders/{reminder_id}/done")
def mark_reminder_done(reminder_id: int = Path(ge=1), biz: Business = Depends(get_business)):
    with biz.store.lock:
        try:
            return complete_reminder(biz.store, reminder_id)
        except StoreError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc