"""Voice for reminders.

Examples:
    "remind me to pay Fresh Dairy on 2026-12-31"  -> reminder saved, due 2026-12-31
    "remind me tomorrow to call Ravi"             -> reminder saved, due tomorrow (India date)
    "remind me to call Ravi"                      -> question: "When should I remind you?"
    "remind me on 2026-12-31"                     -> question: "What should I remind you about?"

A reminder changes no stock, money or Khata balance, so it is saved directly with no
confirm step. A sentence with no reminder word returns None and goes to the normal
voice path. Missing text or date is asked about, and nothing is saved until both are known.

Dates understood: an ISO date (2026-12-31), today, and tomorrow. "kal" is read as tomorrow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .business import Business, _today_ist
from .lang import detect_language
from .reminders import add_reminder
from .store import StoreError

REMIND_WORDS = {
    "remind", "reminder", "remember", "yaad", "yaadh", "gurtu", "gurtucheyyi",
    "याद", "గుర్తు", "గుర్తుచేయి", "గుర్తుకు",
}
TODAY_WORDS = {"today", "aaj", "आज", "ఈరోజు"}
TOMORROW_WORDS = {"tomorrow", "kal", "कल", "రేపు"}
DROP_WORDS = {
    "me", "to", "on", "that", "about", "ki", "ko", "ku", "ni",
    "cheyyi", "cheyandi", "karo", "dilao", "dilaana", "చేయి", "చెయ్యి", "కు", "కి", "ని", "గురించి",
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

QUESTIONS = {
    "en": {
        "text": "What should I remind you about?",
        "date": "When should I remind you? Say a date like 2026-12-31, or tomorrow.",
    },
    "hi": {
        "text": "किस बात का रिमाइंडर लगाऊं?",
        "date": "किस तारीख को याद दिलाऊं? जैसे 2026-12-31 या कल।",
    },
    "te": {
        "text": "ఏ విషయం గుర్తు చేయాలి?",
        "date": "ఏ తేదీన గుర్తు చేయాలి? ఉదాహరణకు 2026-12-31 లేదా రేపు.",
    },
}


@dataclass
class ReminderIntent:
    language: str
    text: str | None = None
    due_on: str | None = None
    question: str | None = None


def parse_reminder(text: str, language: str | None = None) -> ReminderIntent | None:
    """Return a reminder intent, or None when this sentence is not about a reminder."""
    words = [w.strip(".,!?;:\"'()") for w in text.split()]
    words = [w for w in words if w]
    if not any(w.lower() in REMIND_WORDS for w in words):
        return None

    lang = language if language in QUESTIONS else detect_language(text)
    if lang not in QUESTIONS:
        lang = "en"
    prompts = QUESTIONS[lang]

    due_on: str | None = None
    kept: list[str] = []
    for word in words:
        low = word.lower()
        if low in REMIND_WORDS or low in DROP_WORDS:
            continue
        if low in TODAY_WORDS:
            due_on = _today_ist().isoformat()
            continue
        if low in TOMORROW_WORDS:
            due_on = (_today_ist() + timedelta(days=1)).isoformat()
            continue
        if DATE_RE.match(low):
            try:
                due_on = _as_iso(low)
                continue
            except ValueError:
                pass  # not a real date, so it stays part of the text
        kept.append(word)

    reminder_text = " ".join(kept).strip()
    if not reminder_text:
        return ReminderIntent(lang, question=prompts["text"])
    if due_on is None:
        return ReminderIntent(lang, text=reminder_text, question=prompts["date"])
    return ReminderIntent(lang, text=reminder_text, due_on=due_on)


def _as_iso(value: str) -> str:
    return date.fromisoformat(value).isoformat()


def handle_reminder_voice(biz: Business, text: str, language: str | None = None) -> dict[str, Any] | None:
    """Save a reminder from speech, or ask for what is missing. None when not a reminder."""
    intent = parse_reminder(text, language)
    if intent is None:
        return None
    if intent.question:
        return {"status": "needs_verification", "question": intent.question,
                "intent": "reminder", "language": intent.language}
    try:
        with biz.store.lock:
            reminder = add_reminder(biz.store, intent.text, intent.due_on)
    except StoreError as exc:
        return {"status": "needs_verification", "question": str(exc),
                "intent": "reminder", "language": intent.language}
    return {"status": "reminder_saved", "reminder": reminder,
            "intent": "reminder", "language": intent.language}