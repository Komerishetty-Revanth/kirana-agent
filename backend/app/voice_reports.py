"""Voice for cost prices and the cost-based reports.

Examples:
    "milk cost 25"    -> sets milk's cost price to Rs 25 (no stock changes)
    "profit today"    -> today's sales, cost and gross profit, read out
    "stock value"     -> value of stock on hand at cost price

These are answered at once. A cost price changes no stock; it only feeds the reports.
"""

from __future__ import annotations

from typing import Any

from .business import Business, money
from .lang import detect_language
from .parser import _as_number, tokenize
from .reports import stock_value
from .store import StoreError

COST_WORDS = {"cost", "lagat", "लागत", "కాస్ట్"}
PROFIT_WORDS = {"profit", "laabh", "labh", "munafa", "लाभ", "मुनाफा", "లాభం", "లాభాలు"}
VALUE_WORDS = {"value", "worth", "मूल्य", "విలువ"}
STOCK_WORDS = {"stock", "stok", "स्टॉक", "స్టాక్", "సరుకు"}

MESSAGES = {
    "en": {
        "cost_product": "Which product's cost?",
        "cost_amount": "What is the cost of {product}?",
        "cost_set": "{product} cost is set to {cost}.",
        "profit": "Today: sales {revenue}, cost {cost}, profit {profit}.",
        "profit_estimate": "Cost is missing on {missing} item(s), so this profit is an estimate.",
        "value": "Stock value at cost is {total}.",
        "value_missing": "Cost price is missing for {missing} product(s).",
    },
    "hi": {
        "cost_product": "किस सामान की लागत?",
        "cost_amount": "{product} की लागत कितनी?",
        "cost_set": "{product} की लागत {cost} तय हुई।",
        "profit": "आज: बिक्री {revenue}, लागत {cost}, मुनाफा {profit}।",
        "profit_estimate": "{missing} सामान की लागत नहीं है, इसलिए मुनाफा अनुमान है।",
        "value": "लागत पर स्टॉक की कीमत {total} है।",
        "value_missing": "{missing} सामान की लागत अभी नहीं है।",
    },
    "te": {
        "cost_product": "ఏ సరుకు ఖర్చు?",
        "cost_amount": "{product} ఖర్చు ఎంత?",
        "cost_set": "{product} ఖర్చు {cost} గా సెట్ చేశాను.",
        "profit": "ఈరోజు: అమ్మకాలు {revenue}, ఖర్చు {cost}, లాభం {profit}.",
        "profit_estimate": "{missing} సరుకులకు ఖర్చు లేదు, కాబట్టి లాభం అంచనా మాత్రమే.",
        "value": "ఖర్చు ధరలో స్టాక్ విలువ {total}.",
        "value_missing": "{missing} సరుకులకు ఇంకా ఖర్చు సెట్ చేయలేదు.",
    },
}


def _find_product(tokens: list[str], names: list[str]) -> tuple[str, tuple[int, int]] | None:
    """Longest known product name that appears as whole words in the sentence."""
    best: tuple[str, tuple[int, int]] | None = None
    best_size = 0
    for name in names:
        name_tokens = tokenize(name)
        size = len(name_tokens)
        if not size:
            continue
        for start in range(len(tokens) - size + 1):
            if tokens[start:start + size] == name_tokens and size > best_size:
                best = (name, (start, start + size))
                best_size = size
    return best


def _report(message: str, intent: str, lang: str) -> dict[str, Any]:
    return {"status": "report", "intent": intent, "message": message, "language": lang}


def _question(question: str, intent: str, lang: str) -> dict[str, Any]:
    return {"status": "needs_verification", "question": question, "intent": intent, "language": lang}


def handle_cost_or_report(biz: Business, text: str, language: str | None = None) -> dict[str, Any] | None:
    """Answer a cost or report sentence. Returns None when the sentence is not one of these."""
    tokens = tokenize(text)
    has_cost = any(tok in COST_WORDS for tok in tokens)
    has_profit = any(tok in PROFIT_WORDS for tok in tokens)
    has_value = any(tok in VALUE_WORDS for tok in tokens) and any(tok in STOCK_WORDS for tok in tokens)
    if not (has_cost or has_profit or has_value):
        return None

    lang = language if language in MESSAGES else detect_language(text)
    msg = MESSAGES[lang]

    if has_cost:
        found = _find_product(tokens, biz.store.product_names())
        if found is None:
            return _question(msg["cost_product"], "cost", lang)
        name, span = found
        amount = None
        for k, tok in enumerate(tokens):
            if span[0] <= k < span[1] or tok in COST_WORDS:
                continue
            value = _as_number(tok)
            if value is not None:
                amount = value
                break
        # The tokenizer drops minus signs, so "-5" would read as 5. Ask again instead.
        if amount is None or "-" in text:
            return _question(msg["cost_amount"].format(product=name), "cost", lang)
        try:
            saved = biz.set_cost(name, amount)
        except StoreError as exc:
            return _question(str(exc), "cost", lang)
        return _report(msg["cost_set"].format(product=saved["product"], cost=money(saved["cost_paise"])),
                       "cost", lang)

    if has_profit:
        day = biz.profit_report()
        message = msg["profit"].format(
            revenue=money(day["revenue_paise"]),
            cost=money(day["cost_paise"]),
            profit=money(day["gross_profit_paise"]),
        )
        if day["estimated"]:
            message += " " + msg["profit_estimate"].format(missing=day["lines_without_cost"])
        return _report(message, "profit", lang)

    value = stock_value(biz)
    message = msg["value"].format(total=money(value["total_value_paise"]))
    if value["products_without_cost"]:
        message += " " + msg["value_missing"].format(missing=value["products_without_cost"])
    return _report(message, "stock_value", lang)