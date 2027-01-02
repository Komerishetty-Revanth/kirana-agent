"""Payment reminders for customers who owe the shop.

Reminders are prepared, never sent. The owner opens the WhatsApp link, checks the text,
and presses send there. Nothing leaves the app on its own.

"Days waiting" counts from the customer's last payment, or from their first credit
bill if they have never paid. It is a simple measure, not an oldest-bill-first match.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

from .business import IST_OFFSET_MINUTES, Business, _today_ist, money

REMINDER_LANGS = ("en", "hi", "te")

# Hindi and Telugu wording needs review by a native speaker before real use.
MESSAGES = {
    "en": "Hello {name}, this is a reminder from the shop. Your Khata balance is {amount}. "
          "Please pay when you can. Thank you.",
    "hi": "नमस्ते {name}, दुकान की तरफ़ से याद दिलाना है। आपका खाता बाकी {amount} है। "
          "जब हो सके तब चुका दें। धन्यवाद।",
    "te": "నమస్కారం {name}, షాప్ నుంచి గుర్తు చేస్తున్నాం. మీ ఖాతా బాకీ {amount}. "
          "వీలైనప్పుడు చెల్లించండి. ధన్యవాదాలు.",
}


def _india_date(stamp: str | None) -> date | None:
    if not stamp:
        return None
    moment = datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S")
    return (moment + timedelta(minutes=IST_OFFSET_MINUTES)).date()


def message_for(name: str, amount_paise: int, lang: str = "en") -> str:
    template = MESSAGES.get(lang, MESSAGES["en"])
    return template.format(name=name, amount=money(amount_paise))


def whatsapp_link(phone: str | None, text: str) -> str | None:
    """A wa.me link with the text filled in. Indian numbers without a country code get 91."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 10:
        return None
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={quote(text)}"


def due_reminders(biz: Business, min_days: int = 0, lang: str = "en",
                  today: str | None = None) -> list[dict[str, Any]]:
    """Customers who owe money, longest-waiting first."""
    if lang not in REMINDER_LANGS:
        lang = "en"
    today_day = date.fromisoformat(today) if today else _today_ist()
    result: list[dict[str, Any]] = []
    with biz.store.lock:
        customers = biz.conn.execute("SELECT id, name, phone FROM customers ORDER BY name").fetchall()
        for customer in customers:
            balance = biz.balance_paise(customer["id"])
            if balance <= 0:
                continue
            last_payment = biz.conn.execute(
                "SELECT MAX(created_at) FROM khata_entries "
                "WHERE customer_id = ? AND kind = 'payment' AND voided = 0",
                (customer["id"],),
            ).fetchone()[0]
            first_credit = biz.conn.execute(
                "SELECT MIN(created_at) FROM khata_entries "
                "WHERE customer_id = ? AND kind = 'credit' AND voided = 0",
                (customer["id"],),
            ).fetchone()[0]
            since = _india_date(last_payment or first_credit)
            days = (today_day - since).days if since else 0
            if days < min_days:
                continue
            text = message_for(customer["name"], balance, lang)
            result.append({
                "customer_id": customer["id"],
                "name": customer["name"],
                "phone": customer["phone"],
                "balance_paise": balance,
                "days_waiting": days,
                "waiting_since": "last payment" if last_payment else "first credit",
                "message": text,
                "whatsapp_url": whatsapp_link(customer["phone"], text),
            })
    result.sort(key=lambda row: (-row["days_waiting"], row["name"]))
    return result