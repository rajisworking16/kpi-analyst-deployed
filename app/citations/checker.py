"""Check every number in a draft against the queries cited in its sentence.

Implements the rounding rule in the package docstring (app/citations/__init__.py).
Input: the draft text and the run's QueryRecords. Output: a CitationReport with one
CheckedNumber per number, plus the two rates the evals report:
  unsupported_rate   unsupported numbers / all numbers
  citation_coverage  numbers in a sentence with a valid citation / all numbers
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.citations.numbers import DraftNumber, citations_in, extract_numbers, split_sentences
from app.tools.records import QueryRecord


@dataclass
class CheckedNumber:
    text: str
    sentence: int  # index of the sentence it appears in
    cited: list[str]  # valid query ids cited in that sentence
    supported: bool
    matched_query: str | None = None


@dataclass
class CitationReport:
    numbers: list[CheckedNumber] = field(default_factory=list)
    invalid_citations: list[str] = field(default_factory=list)

    @property
    def total_numbers(self) -> int:
        return len(self.numbers)

    @property
    def unsupported_numbers(self) -> int:
        return sum(not n.supported for n in self.numbers)

    @property
    def unsupported_rate(self) -> float | None:
        return self.unsupported_numbers / self.total_numbers if self.numbers else None

    @property
    def citation_coverage(self) -> float | None:
        cited = sum(bool(n.cited) for n in self.numbers)
        return cited / self.total_numbers if self.numbers else None

    @property
    def passed(self) -> bool:
        return self.unsupported_numbers == 0 and not self.invalid_citations

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "total_numbers": self.total_numbers,
            "unsupported_numbers": self.unsupported_numbers,
            "unsupported_rate": self.unsupported_rate,
            "citation_coverage": self.citation_coverage,
            "passed": self.passed,
        }


def stored_values(result: Any) -> list[float]:
    """Every finite number anywhere in a tool result (booleans are not numbers)."""
    if isinstance(result, bool) or result is None:
        return []
    if isinstance(result, int | float):
        return [float(result)] if math.isfinite(result) else []
    if isinstance(result, dict):
        return [v for item in result.values() for v in stored_values(item)]
    if isinstance(result, list):
        return [v for item in result for v in stored_values(item)]
    return []


def _round_half_up(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def matches(number: DraftNumber, stored: float) -> bool:
    """The rounding rule: stored value, rounded to the draft's precision, equals it."""
    candidates = [abs(Decimal(str(stored)))]
    if number.is_percent:
        candidates.append(candidates[0] * 100)  # stored as a ratio
    for c in candidates:
        if _round_half_up(c.scaleb(-number.scale_exp), number.decimals) == number.magnitude:
            return True
    return False


def check_draft(draft: str, records: dict[str, QueryRecord]) -> CitationReport:
    """Check `draft` against `records` (query_id -> QueryRecord of this run)."""
    report = CitationReport()
    values = {qid: stored_values(rec.result) for qid, rec in records.items()}
    for i, sentence in enumerate(split_sentences(draft)):
        ids = citations_in(sentence)
        valid = [q for q in ids if q in records]
        report.invalid_citations += [q for q in ids if q not in records]
        for number in extract_numbers(sentence):
            hit = next((q for q in valid if any(matches(number, v) for v in values[q])), None)
            report.numbers.append(
                CheckedNumber(number.text, i, valid, hit is not None, hit)
            )
    report.invalid_citations = list(dict.fromkeys(report.invalid_citations))
    return report
