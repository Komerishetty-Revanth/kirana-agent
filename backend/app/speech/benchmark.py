"""Measures how well spoken or typed words are read: intent, product, quantity and unit.

What this measures: the parser, on the words it is given. It does not measure speech
recognition. For a speech result, record real shop sentences, transcribe them with a provider,
and put the transcripts in "heard". Hand-written "heard" text tests the parser only.

Run from backend/:  python -m app.speech.benchmark benchmarks/speech_cases.json
"""

from __future__ import annotations

import json
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ..parser import parse_utterance

FIELDS = ("intent", "product", "qty", "unit")


def normalise(text: str) -> str:
    """Lower case; punctuation, symbols and control characters become spaces.

    Letters and combining vowel signs (matras, virama) in Telugu and Hindi script are kept.
    Python's regex \\w does not match combining marks, so it must not be used here.
    """
    pieces = []
    for ch in text.lower():
        category = unicodedata.category(ch)
        pieces.append(" " if category[0] in "PSC" else ch)
    return " ".join("".join(pieces).split())


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Share of words that differ (substitutions, deletions and insertions) from the reference."""
    ref = normalise(reference).split()
    hyp = normalise(hypothesis).split()
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, 1):
        current = [i]
        for j, hyp_word in enumerate(hyp, 1):
            current.append(min(
                previous[j] + 1,                                 # deletion
                current[j - 1] + 1,                              # insertion
                previous[j - 1] + (ref_word != hyp_word),        # substitution or match
            ))
        previous = current
    return previous[-1] / len(ref)


@dataclass
class CaseResult:
    case_id: str
    heard: str
    expected: dict[str, Any]
    got: dict[str, Any]
    checked: dict[str, bool] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(self.checked.values())


def score_case(case: dict[str, Any], products: list[str]) -> CaseResult:
    """Run one case through the parser. Only the fields listed in `expected` are checked."""
    expected = case["expected"]
    parsed = parse_utterance(case["heard"], products)
    item = parsed.items[0] if parsed.items else None
    got = {
        "intent": parsed.intent,
        "product": item.product if item else None,
        "qty": item.qty if item else None,
        "unit": item.unit if item else None,
    }
    checked = {name: got[name] == expected[name] for name in FIELDS if name in expected}
    return CaseResult(case["id"], case["heard"], expected, got, checked)


def run_benchmark(cases: list[dict[str, Any]], products: list[str]) -> dict[str, Any]:
    results = [score_case(case, products) for case in cases]
    per_field = {name: {"checked": 0, "correct": 0} for name in FIELDS}
    for result in results:
        for name, passed in result.checked.items():
            per_field[name]["checked"] += 1
            per_field[name]["correct"] += int(passed)
    passed_cases = sum(1 for result in results if result.ok)
    return {
        "cases": len(results),
        "cases_passed": passed_cases,
        "case_accuracy": round(passed_cases / len(results), 3) if results else None,
        "per_field": {
            name: {**counts,
                   "accuracy": round(counts["correct"] / counts["checked"], 3)
                   if counts["checked"] else None}
            for name, counts in per_field.items()
        },
        "failures": [
            {"id": r.case_id, "heard": r.heard, "expected": r.expected, "got": r.got}
            for r in results if not r.ok
        ],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m app.speech.benchmark <cases.json>", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as handle:
        data = json.load(handle)
    summary = run_benchmark(data["cases"], data["products"])
    summary["note"] = data.get("note", "")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))