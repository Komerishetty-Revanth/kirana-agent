"""Turn a recognised utterance into an intent plus line items.

The parser never changes stock. It only reports what it heard and whether
anything (product, quantity, unit) is missing or unclear, so the app can ask
the user to verify before anything is confirmed.
"""

from __future__ import annotations

import re
import string
from collections.abc import Sequence
from dataclasses import dataclass, field

from .lang import (
    INTENT_KEYWORDS,
    INTENT_PRIORITY,
    MAX_SANE_QTY,
    NUMBER_WORDS,
    OR_WORDS,
    PRODUCT_SYNONYMS,
    PROMPTS,
    UNIT_ALIASES,
    detect_language,
    localized_product,
    to_ascii_digits,
)

PUNCT = string.punctuation + "।॥,.?!"
STOCK_INTENTS = {"add", "receive", "sale", "order"}
WINDOW = 3  # how many tokens away a number may sit from a product name
_PRODUCT_FILLER_WORDS = {
    "a", "an", "and", "can", "for", "give", "i", "me", "my", "of", "please",
    "product", "stock", "the", "to", "want", "we", "you", "need", "item",
    "hai", "he", "ko", "lo", "naku", "ki", "ku", "low",
}


def tokenize(text: str) -> list[str]:
    text = to_ascii_digits(text.lower())
    text = text.replace("-", " ")
    # "1l" -> "1 l", "20packets" -> "20 packets"
    text = re.sub(r"(\d)([^\W\d_])", r"\1 \2", text)
    return [t for t in (tok.strip(PUNCT) for tok in text.split()) if t]


_INTENT_WORDS = {
    token
    for keywords in INTENT_KEYWORDS.values()
    for keyword in keywords
    for token in tokenize(keyword)
}


# Longest phrases first so "cool drink" wins over any shorter overlap.
_SYNONYM_INDEX: list[tuple[list[str], str]] = sorted(
    (
        (tokenize(syn), canonical)
        for canonical, syns in PRODUCT_SYNONYMS.items()
        for syn in syns
    ),
    key=lambda pair: -len(pair[0]),
)


@dataclass
class ParsedItem:
    product: str | None
    product_text: str
    qty: float | None = None
    unit: str | None = None
    reasons: list[str] = field(default_factory=list)
    options: list[float | None] = field(default_factory=list)  # for "2 or 3"

    @property
    def needs_verification(self) -> bool:
        return bool(self.reasons)


@dataclass
class ParseResult:
    intent: str
    language: str
    items: list[ParsedItem]
    raw: str
    question: str | None = None  # what to ask the user, in their language

    @property
    def needs_verification(self) -> bool:
        return self.question is not None or any(i.needs_verification for i in self.items)


def _as_number(token: str) -> float | None:
    if re.fullmatch(r"\d+(\.\d+)?", token):
        return float(token)
    if token in NUMBER_WORDS:
        return float(NUMBER_WORDS[token])
    return None


def detect_intent(tokens: list[str]) -> str:
    padded = " " + " ".join(tokens) + " "
    for intent in INTENT_PRIORITY:
        for keyword in INTENT_KEYWORDS[intent]:
            if f" {keyword} " in padded:
                return intent
    return "unknown"


def _find_products(
    tokens: list[str],
    known_products: Sequence[str] = (),
) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    taken: set[int] = set()
    catalogue_index = []
    for name in known_products:
        if tokenize(name):
            catalogue_index.append((tokenize(name), name))
            aliases = PRODUCT_SYNONYMS.get(name.strip().casefold(), [])
            catalogue_index.extend((tokenize(alias), name) for alias in aliases)
    product_index = [
        *((syn_tokens, canonical) for syn_tokens, canonical in catalogue_index),
        *((syn_tokens, canonical) for syn_tokens, canonical in _SYNONYM_INDEX),
    ]
    product_index.sort(key=lambda pair: -len(pair[0]))
    for syn_tokens, canonical in product_index:
        n = len(syn_tokens)
        if n == 0:
            continue
        for i in range(len(tokens) - n + 1):
            if tokens[i : i + n] == syn_tokens and not taken.intersection(range(i, i + n)):
                spans.append((i, i + n, canonical))
                taken.update(range(i, i + n))
    return sorted(spans)


def _infer_product(tokens: list[str]) -> tuple[int, int, str] | None:
    removable = _PRODUCT_FILLER_WORDS | set(NUMBER_WORDS) | set(UNIT_ALIASES) | _INTENT_WORDS
    product_tokens = [(index, token) for index, token in enumerate(tokens) if token not in removable
                      and _as_number(token) is None]
    if not product_tokens:
        return None
    product_name = " ".join(token for _, token in product_tokens)
    return product_tokens[0][0], product_tokens[-1][0] + 1, product_name


def parse_utterance(
    text: str,
    known_products: Sequence[str] | None = None,
    language: str | None = None,
) -> ParseResult:
    language = language or detect_language(text)
    tokens = tokenize(text)
    intent = detect_intent(tokens)
    spans = _find_products(tokens, known_products or ())
    if not spans and intent in STOCK_INTENTS:
        inferred = _infer_product(tokens)
        if inferred is not None:
            spans = [inferred]
    used_numbers: set[int] = set()
    items: list[ParsedItem] = []

    for start, end, canonical in spans:
        item = ParsedItem(product=canonical, product_text=" ".join(tokens[start:end]))

        # Candidate numbers on each side, nearest first.
        left = [k for k in range(start - 1, max(-1, start - WINDOW - 1), -1)
                if _as_number(tokens[k]) is not None and k not in used_numbers]
        right = [k for k in range(end, min(len(tokens), end + WINDOW))
                 if _as_number(tokens[k]) is not None and k not in used_numbers]
        candidates = left or right

        if candidates:
            k = candidates[0]
            # Span from the outermost candidate to the product name, so
            # "2 or 3 milk" is caught even though "or" sits between the numbers.
            lo = min(min(candidates), start)
            hi = max(max(candidates) + 1, end)
            joined_by_or = any(tokens[w] in OR_WORDS for w in range(lo, hi))
            if len(candidates) > 1 and joined_by_or:
                item.reasons.append("unclear_qty")
                item.options = [_as_number(tokens[c]) for c in candidates[:2]]
            value = _as_number(tokens[k])
            used_numbers.add(k)
            if value is not None and value <= 0:
                item.reasons.append("bad_qty")
            elif value is not None and value > MAX_SANE_QTY:
                item.reasons.append("big_qty")
            item.qty = value
            # Unit is the word right after the number ("1 l", "20 packets").
            if k + 1 < len(tokens) and tokens[k + 1] in UNIT_ALIASES:
                item.unit = UNIT_ALIASES[tokens[k + 1]]
        elif intent in STOCK_INTENTS:
            item.reasons.append("missing_qty")

        items.append(item)

    result = ParseResult(intent=intent, language=language, items=items, raw=text)
    prompts = PROMPTS[language]

    if intent == "sale" and known_products is not None:
        known_names = {name.casefold() for name in known_products}
        untracked = next(
            (item for item in items if item.product and item.product.casefold() not in known_names),
            None,
        )
        if untracked is not None:
            result.question = prompts["untracked"].format(
                product=localized_product(untracked.product, language))

    if intent == "unknown":
        if items and all(i.qty is None for i in items):
            # Just a product name ("milk entha") means the user wants to see stock.
            result.intent = "check"
        else:
            result.question = prompts["unknown_intent"]
    elif intent in STOCK_INTENTS and not items and intent != "order":
        result.question = prompts["need_product"]
    elif intent in STOCK_INTENTS:
        for item in items:
            if "missing_qty" in item.reasons:
                result.question = prompts["need_qty"].format(
                    product=localized_product(item.product, language))
                break
            if "unclear_qty" in item.reasons:
                shown = " ".join(f"{v:g}" for v in item.options if v is not None)
                result.question = prompts["unclear_qty"].format(
                    options=shown.replace(" ", " or "),
                    product=localized_product(item.product, language))
                break
            if "big_qty" in item.reasons:
                result.question = prompts["big_qty"].format(
                    qty=int(item.qty), product=localized_product(item.product, language))
                break
            if "bad_qty" in item.reasons:
                result.question = prompts["bad_qty"].format(
                    product=localized_product(item.product, language))
                break

    return result