"""Turn the text read from a bill into purchase lines.

Bills differ: the columns can come in any order, and a bill may print a selling price (MRP,
SP, retail), a discount % or GST %. The rules are:

* Cost (rate) is the figure that agrees with quantity, rate and amount. A line is accepted only
  when that agreement holds, within rounding, after any labelled discount or GST is applied.
* A figure labelled MRP, SP, selling or retail is the selling price. It is kept apart from the
  cost and never used as cost.
* Anything that does not agree is returned with status "check" for the user to fix. Nothing is
  guessed.
"""

from __future__ import annotations

import difflib
import itertools
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any

from .lang import to_ascii_digits

NUMBER = re.compile(r"\d+(?:\.\d+)?")
LONG_CODE = re.compile(r"^\d{5,}$")  # HSN codes, batch numbers and phone-like codes
MAX_LINES = 60
MAX_NUMBERS = 14  # keeps the search over number combinations small

# Labelled figures are removed from the line before the cost search, so they cannot be mistaken for cost.
SELLING_LABEL = re.compile(
    r"(?<!\w)(?:mrp|m\.r\.p\.?|sp|s\.p\.?|selling(?:\s+price)?|sale\s+rate|retail)(?!\w)"
    r"[^\d\n]{0,8}(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
DISC_LABEL = re.compile(r"(?<!\w)(?:disc|discount)(?!\w)[^\d\n]{0,8}(\d+(?:\.\d+)?)", re.IGNORECASE)
DISC_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
GST_LABEL = re.compile(r"(?<!\w)(cgst|sgst|igst|gst)(?!\w)[^\d\n]{0,8}(\d+(?:\.\d+)?)", re.IGNORECASE)

# Lines with these words are totals and footers: never stock lines.
TOTAL_WORDS = ("total", "net amount", "net amt", "rounding", "amount in words", "signature",
               "authorised", "authorized", "declaration", "page no")
# Lines with these words are usually tax, discount or header lines: skipped unless they reconcile.
SKIP_WORDS = (
    "total", "net amount", "net amt", "gst", "cgst", "sgst", "igst", "tax", "rounding",
    "invoice", "signature", "authorised", "authorized", "declaration", "tcs", "discount",
    "amount in words", "stamp", "page no", "date",
)
# Words that describe a number rather than name a product.
JUNK = {
    "rs", "pcs", "pc", "nos", "no", "kg", "gm", "g", "ltr", "ml", "hsn", "batch", "mrp",
    "qty", "rate", "amt", "amount", "taxable", "disc", "x", "pkt", "packet", "nag", "st",
    "uom", "fr", "per", "pack", "cgst", "sgst", "sp", "selling", "retail", "price",
}


@dataclass
class BillLine:
    raw: str
    product: str | None
    qty: float | None = None
    rate: float | None = None  # cost price, from the bill
    taxable: float | None = None
    selling_price: float | None = None  # from an MRP / SP column; never used as cost
    status: str = "check"  # "ok": known product, clean numbers; "new_product": clean, not in catalogue
    reasons: list[str] = field(default_factory=list)


@dataclass
class Terms:
    selling_price: float | None = None
    discount: float = 0.0  # percent
    gst: float = 0.0  # percent (CGST + SGST, or IGST)


def _take_terms(line: str) -> tuple[str, Terms]:
    """Remove labelled selling price, discount and GST figures from the line; return what was found."""
    terms = Terms()
    match = SELLING_LABEL.search(line)
    if match:
        terms.selling_price = float(match.group(1))
        line = line[:match.start(1)] + " " + line[match.end(1):]
    match = DISC_LABEL.search(line)
    if match:
        terms.discount = float(match.group(1))
        line = line[:match.start(1)] + " " + line[match.end(1):]
    else:
        match = DISC_PERCENT.search(line)  # a bare "5%" with no GST word beside it is a discount
        if match and not re.search(r"gst|igst|cgst|sgst", line, re.IGNORECASE):
            terms.discount = float(match.group(1))
            line = line[:match.start(1)] + " " + line[match.end(1):]
    gst_parts = []
    for match in list(GST_LABEL.finditer(line)):
        gst_parts.append((match.group(1).lower(), float(match.group(2))))
    if gst_parts:
        kinds = dict(gst_parts)
        terms.gst = kinds["igst"] if "igst" in kinds else sum(
            v for k, v in gst_parts if k in ("cgst", "sgst")) or kinds.get("gst", 0.0)
        line = GST_LABEL.sub(" ", line)
    return line, terms


def _numbers(line: str) -> list[float]:
    line = re.sub(r"(?<=\d),(?=\d{3}\b)", "", line)  # 1,234.00 -> 1234.00
    tokens = line.split()
    # Words that mix letters and digits (RS.10, 20.6G, 1J61129) are sizes, labels or codes.
    tokens = [tok for tok in tokens if not (re.search(r"\d", tok) and re.search(r"[^\W\d_]", tok))]
    # A leading serial number ("1  CDM ...") is not part of the line's figures.
    if (len(tokens) > 1 and re.fullmatch(r"\d{1,3}", tokens[0])
            and re.search(r"[^\W\d_]", tokens[1])):
        tokens = tokens[1:]
    found: list[float] = []
    for tok in tokens:
        for match in NUMBER.finditer(tok):
            token = match.group(0)
            if LONG_CODE.match(token):
                continue
            found.append(float(token))
    return found[:MAX_NUMBERS]


def _readings(numbers: list[float], factor: float = 1.0) -> list[tuple[float, float, float]]:
    """Every (quantity, rate, amount) where quantity x rate x factor equals the amount.

    factor is (1 - discount) x (1 + GST). Quantity and rate can swap places on a printed line,
    so a pair is kept once. The whole number is the quantity; when both are whole or both
    decimal, the printed order is kept."""
    found: dict[tuple[float, tuple[float, float]], tuple[float, float, float]] = {}
    for a_i, b_i, t_i in itertools.permutations(range(len(numbers)), 3):
        a, b, taxable = numbers[a_i], numbers[b_i], numbers[t_i]
        if a <= 0 or b <= 0 or taxable <= 0:
            continue
        # The rate is printed to 2 decimals, so allow a little more error for larger quantities.
        if abs(a * b * factor - taxable) > 0.01 * max(1.0, min(a, b)) + 0.05:
            continue
        key = (round(taxable, 2), tuple(sorted((round(a, 2), round(b, 2)))))
        if key in found:
            continue
        if a.is_integer() == b.is_integer():
            qty, rate = a, b
        else:
            qty, rate = (a, b) if a.is_integer() else (b, a)
        found[key] = (qty, rate, taxable)
    return sorted(found.values())


def _cost_readings(numbers: list[float], terms: Terms) -> list[tuple[float, float, float]]:
    """Try the plain reading first; if the line has a labelled discount or GST, try with those applied."""
    readings = _readings(numbers)
    if readings or (terms.discount == 0 and terms.gst == 0):
        return readings
    factor = (1 - terms.discount / 100) * (1 + terms.gst / 100)
    return _readings(numbers, factor)


def _product_text(line: str) -> str:
    """The words of the line that could be a product name, with numbers and column words removed."""
    kept = [tok for tok in to_ascii_digits(line).split()
            if not (re.search(r"\d", tok) and re.search(r"[^\W\d_]", tok))]
    text = NUMBER.sub(" ", " ".join(kept))
    words = []
    for token in re.split(r"[\s,;:|/()\[\]*=@+%]+", text):
        token = token.strip(" .-")
        if not token or any(ch.isdigit() for ch in token) or token.lower() in JUNK:
            continue
        words.append(token)
    return " ".join(words)[:60]


def _match_product(name_text: str, product_names: list[str]) -> str | None:
    """A known product name that appears as whole words in the text, else a close spelling."""
    if not name_text:
        return None
    lowered = name_text.lower()
    best: str | None = None
    for candidate in product_names:
        needle = candidate.strip().lower()
        if needle and re.search(r"(?<!\S)" + re.escape(needle) + r"(?!\S)", lowered):
            if best is None or len(candidate) > len(best):
                best = candidate
    if best is not None:
        return best
    by_lower = {candidate.strip().lower(): candidate for candidate in product_names if candidate.strip()}
    close = difflib.get_close_matches(lowered, list(by_lower), n=1, cutoff=0.8)
    return by_lower[close[0]] if close else None


def _has_name(name_text: str) -> bool:
    """True when some word has at least 3 letters or vowel signs (Telugu/Hindi marks count)."""
    return any(
        sum(1 for ch in word if unicodedata.category(ch)[0] in "LM") >= 3
        for word in name_text.split()
    )


def parse_bill(text: str, product_names: list[str]) -> dict[str, Any]:
    lines: list[BillLine] = []
    for raw in text.splitlines():
        line = to_ascii_digits(raw).strip()
        if not line or not any(ch.isdigit() for ch in line):
            continue
        if len(lines) >= MAX_LINES:
            break

        lowered = line.lower()
        if any(word in lowered for word in TOTAL_WORDS):
            continue
        line, terms = _take_terms(line)
        name_text = _product_text(line)
        product = _match_product(name_text, product_names)
        readings = _cost_readings(_numbers(line), terms)
        # A tax or discount column word on a real item line is fine; it only means "not a stock line"
        # when the numbers do not reconcile.
        if not readings and any(word in lowered for word in SKIP_WORDS):
            continue
        entry = BillLine(raw=raw.strip(), product=product or name_text or None,
                         selling_price=terms.selling_price)

        if len(readings) == 1:
            entry.qty, entry.rate, entry.taxable = readings[0]
            if not _has_name(name_text):
                entry.reasons.append("product name not clear")
            elif product:
                entry.status = "ok"
            elif entry.product:
                # Not yet in the catalogue: shown for checking before it is saved.
                entry.status = "new_product"
            else:
                entry.reasons.append("product name not found")
        elif not readings:
            entry.reasons.append("quantity, rate and amount do not agree")
        else:
            entry.reasons.append("more than one reading fits these numbers")
        lines.append(entry)

    rows = [asdict(line) for line in lines]
    return {
        "lines": rows,
        "ok": sum(1 for row in rows if row["status"] == "ok"),
        "new_product": sum(1 for row in rows if row["status"] == "new_product"),
        "check": sum(1 for row in rows if row["status"] == "check"),
    }