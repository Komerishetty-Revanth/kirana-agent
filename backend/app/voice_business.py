"""Voice for bills and Khata payments.

Stock sentences keep going through parser.parse_utterance. This module takes over only when
a sentence has a bill word ("bill") or a payment word ("paid", "jama") and, for payments, a
known customer. Everything it proposes is a pending action. Nothing is saved until the user
confirms it.

Examples:
    "Ramesh bill 2 milk credit"            -> bill for Ramesh's Khata, awaiting confirmation
    "Ramesh bill 2 milk credit paid 20"    -> same bill, Rs 20 paid now
    "Ramesh bill 2 milk discount 5"        -> same bill with Rs 5 off
    "Ramesh paid 20"                       -> Khata payment of Rs 20, awaiting confirmation
    "Ramesh bill 2 milk"                   -> question: "Whose Khata should this go to?" is only asked for credit
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .business import Business
from .lang import detect_language
from .parser import UNIT_ALIASES, _as_number, _find_products, parse_utterance, tokenize
from .store import StoreError
from .voice_remainders import handle_reminder_voice
from .voice_reports import handle_cost_or_report

BUSINESS_KINDS = {"bill", "khata_payment", "supplier_payment", "purchase", "void_sale", "void_khata_payment", "void_purchase"}
BILL_WORDS = {"bill", "billu", "bills", "बिल", "బిల్", "బిల్లు"}
UPI_WORDS = {"upi", "gpay", "phonepe", "paytm", "यूपीआई", "యుపిఐ"}
CREDIT_WORDS = {
    "credit", "khata", "khatha", "khatalo", "udhaar", "udhar", "udhari",
    "उधार", "खाता", "खाते", "అరువు", "ఉధార్", "ఖాతా", "ఖాతాలో",
}
PAY_WORDS = {
    "paid", "payment", "jama", "diya", "diye", "ichadu", "ichindi", "chellinchaadu",
    "chellinchindi", "जमा", "दिए", "दिया", "चुकाया",
    "చెల్లించాడు", "చెల్లించింది", "ఇచ్చాడు", "ఇచ్చింది",
}

DISCOUNT_WORDS = {"discount", "chhoot", "chhut", "छूट", "తగ్గింపు"}
PAID_NOW_WORDS = {
    "paid", "diya", "diye", "दिया", "दिए", "ఇచ్చాడు", "ఇచ్చింది", "చెల్లించాడు", "చెల్లించింది",
}

QUESTIONS = {
    "en": {
        "no_items": "Which items and quantities should go in the bill?",
        "missing_qty": "How many {product}?",
        "unknown_item": "I do not know '{product}'. Which product did you mean?",
        "credit_customer": "Whose Khata should this go to?",
        "payment_customer": "Which customer paid?",
        "payment_amount": "How much was paid?",
    },
    "hi": {
        "no_items": "बिल में कौन सा सामान और कितना?",
        "missing_qty": "{product} कितना?",
        "unknown_item": "'{product}' कौन सा सामान है? दोबारा बताइए।",
        "credit_customer": "किसके खाते में लिखूं?",
        "payment_customer": "किस ग्राहक ने दिया?",
        "payment_amount": "कितनी रकम मिली?",
    },
    "te": {
        "no_items": "బిల్లులో ఏ సరుకు, ఎంత?",
        "missing_qty": "{product} ఎంత?",
        "unknown_item": "'{product}' ఏ సరుకు? మళ్లీ చెప్పండి.",
        "credit_customer": "ఏ కస్టమర్ ఖాతాలో రాయాలి?",
        "payment_customer": "ఏ కస్టమర్ చెల్లించారు?",
        "payment_amount": "ఎంత చెల్లించారు?",
    },
}


@dataclass
class BusinessIntent:
    kind: str                       # "bill" or "khata_payment"
    language: str
    question: str | None = None     # set when something must be verified first
    lines: list[dict[str, Any]] = field(default_factory=list)
    mode: str = "cash"
    customer: str | None = None
    amount: float | None = None
    discount: float = 0.0
    paid: float | None = None       # paid now, credit bills only


def _find_customer(tokens: list[str], names: list[str]) -> tuple[str, tuple[int, int]] | None:
    """Longest known customer name that appears as whole words in the sentence."""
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


def _unknown_item_after_number(tokens: list[str], product_names: list[str],
                               customer_span: tuple[int, int]) -> str | None:
    """Return the first word that follows a quantity but is not a known product.

    The stock parser only builds items for known products on a bill, so
    "bill 2 milk 2 unicorn" would otherwise bill the milk and drop the rest silently.
    """
    known = set()
    for start, end, _ in _find_products(tokens, product_names):
        known.update(range(start, end))
    keywords = BILL_WORDS | UPI_WORDS | CREDIT_WORDS | PAY_WORDS
    for k, tok in enumerate(tokens[:-1]):
        if _as_number(tok) is None or customer_span[0] <= k < customer_span[1]:
            continue
        nxt = tokens[k + 1]
        if (k + 1) in known or nxt in UNIT_ALIASES or nxt in keywords:
            continue
        if _as_number(nxt) is not None or customer_span[0] <= k + 1 < customer_span[1]:
            continue
        return nxt
    return None


def _overlaps_dropped(drop: set[int], index: int) -> bool:
    return index in drop or (index + 1) in drop


def _pull_discount_and_paid(tokens: list[str]) -> tuple[list[str], float, float | None]:
    """Remove "discount 5" and "paid 20" from a bill sentence so the item parser never sees them."""
    discount = 0.0
    paid: float | None = None
    drop: set[int] = set()
    for k, tok in enumerate(tokens[:-1]):
        value = _as_number(tokens[k + 1])
        if value is None:
            continue
        if tok in DISCOUNT_WORDS and not _overlaps_dropped(drop, k):
            discount = value
            drop.update({k, k + 1})
        elif tok in PAID_NOW_WORDS and paid is None and not _overlaps_dropped(drop, k):
            paid = value
            drop.update({k, k + 1})
    cleaned = [tok for i, tok in enumerate(tokens) if i not in drop]
    return cleaned, discount, paid


def parse_business(text: str, product_names: list[str], customer_names: list[str],
                   language: str | None = None) -> BusinessIntent | None:
    """Return a bill or payment intent, or None when this is not a business sentence."""
    language = language if language in QUESTIONS else detect_language(text)
    prompts = QUESTIONS[language]
    tokens = tokenize(text)
    has_bill = any(tok in BILL_WORDS for tok in tokens)
    has_pay = any(tok in PAY_WORDS for tok in tokens)
    if not has_bill and not has_pay:
        return None

    found = _find_customer(tokens, customer_names)
    customer_name, customer_span = found if found else (None, (-1, -1))

    if has_pay and not has_bill:
        if customer_name is None:
            return BusinessIntent("khata_payment", language, question=prompts["payment_customer"])
        amount = None
        for k, tok in enumerate(tokens):
            if customer_span[0] <= k < customer_span[1]:
                continue
            value = _as_number(tok)
            if value is not None:
                amount = value
                break
        if amount is None:
            return BusinessIntent("khata_payment", language, customer=customer_name,
                                  question=prompts["payment_amount"])
        return BusinessIntent("khata_payment", language, customer=customer_name, amount=amount)

    # Bill: discount and paid-now amounts are taken out first, then the stock parser reads the items.
    tokens, discount, paid = _pull_discount_and_paid(tokens)
    text = " ".join(tokens)
    found = _find_customer(tokens, customer_names)
    customer_name, customer_span = found if found else (None, (-1, -1))
    parsed = parse_utterance(text, product_names, language)
    unknown = _unknown_item_after_number(tokens, product_names, customer_span)
    if unknown is not None:
        return BusinessIntent("bill", language, question=prompts["unknown_item"].format(product=unknown))
    lines: list[dict[str, Any]] = []
    for item in parsed.items:
        if item.reasons or item.qty is None:
            return BusinessIntent("bill", language, question=prompts["missing_qty"].format(product=item.product))
        lines.append({"product": item.product, "qty": item.qty})
    if not lines:
        return BusinessIntent("bill", language, question=prompts["no_items"])

    if any(tok in UPI_WORDS for tok in tokens):
        mode = "upi"
    elif any(tok in CREDIT_WORDS for tok in tokens):
        mode = "credit"
    else:
        mode = "cash"

    if mode == "credit" and customer_name is None:
        return BusinessIntent("bill", language, question=prompts["credit_customer"])

    return BusinessIntent("bill", language, lines=lines, mode=mode, customer=customer_name,
                          discount=discount, paid=paid if mode == "credit" else None)


def handle_business_voice(biz: Business, text: str, language: str | None = None) -> dict[str, Any] | None:
    """Propose a bill or Khata payment from speech. Returns None for ordinary stock sentences."""
    reminder = handle_reminder_voice(biz, text, language)
    if reminder is not None:
        return reminder
    report = handle_cost_or_report(biz, text, language)
    if report is not None:
        return report
    customer_ids = {row["name"]: row["id"] for row in biz.customers()}
    intent = parse_business(text, biz.store.product_names(), list(customer_ids), language)
    if intent is None:
        return None
    if intent.question:
        return {"status": "needs_verification", "question": intent.question,
                "intent": intent.kind, "language": intent.language}
    try:
        if intent.kind == "bill":
            customer_id = customer_ids.get(intent.customer) if intent.customer else None
            action = biz.propose_bill(intent.lines, intent.discount, intent.mode, customer_id, intent.paid)
        else:
            action = biz.propose_payment(customer_ids[intent.customer], intent.amount)
    except StoreError as exc:
        return {"status": "needs_verification", "question": str(exc),
                "intent": intent.kind, "language": intent.language}
    return {"status": "awaiting_confirmation", "action": action,
            "intent": intent.kind, "language": intent.language}