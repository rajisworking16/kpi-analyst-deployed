"""The v1 number-checking method, rewritten here for the "v1 questions (tuning set)"
comparison column. Not imported from v1; written from its documented behaviour
(ai-kpi-analyst src/verify.py).

How v1 decided a number was supported (and how it differs from rule A):
  * 1% relative tolerance, OR equal after rounding to the decimals shown
    (rule A: rounding only, no tolerance)
  * a number may be read as itself, /100 or x100 (percent and fraction are
    interchangeable even without a % sign) (rule A: x100 only for numbers with %)
  * evidence = every query the run made, cited or not; v1 let every number match its
    always-available decomposition tables (rule A: only queries cited in the sentence)
  * sign ignored (same as rule A)

Number extraction is shared with rule A (app/citations/numbers.py), so the two columns
differ only in how a number is matched.
"""

from __future__ import annotations

from app.citations.checker import stored_values
from app.citations.numbers import DraftNumber, extract_numbers
from app.tools.records import QueryRecord

REL_TOL = 0.01  # v1 config.VERIFY_REL_TOL


def _close(target: float, cand: float, decimals: int | None, scale: float) -> bool:
    t, c = abs(target), abs(cand)
    if c == 0 or t == 0:
        return t == c
    if abs(t - c) / c <= REL_TOL:
        return True
    if decimals is not None:
        return round(c / scale, decimals) == round(t / scale, decimals)
    return False


def v1_supported(number: DraftNumber, values: list[float]) -> bool:
    scale = 10.0 ** number.scale_exp
    value = float(number.magnitude) * scale
    d = number.decimals
    variants = [(value, d), (value / 100, d + 2), (value * 100, None)]
    if number.is_percent:
        variants.insert(0, (value / 100, d + 2))
    return any(_close(v, c, dec, scale) for v, dec in variants for c in values)


def v1_check(draft: str, records: list[QueryRecord]) -> dict[str, int]:
    """{"total": numbers in draft, "unsupported": numbers v1's method would flag}."""
    values = [v for r in records for v in stored_values(r.result)]
    numbers = extract_numbers(draft)
    unsupported = sum(not v1_supported(n, values) for n in numbers)
    return {"total": len(numbers), "unsupported": unsupported}
