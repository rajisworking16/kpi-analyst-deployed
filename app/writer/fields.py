"""Look up a field in a query result, and format its value for the answer text.

The writer names fields ("value", "segments[0].contribution"); this module turns them
into text. It is where rule A is met by construction: every number in an answer is
a stored result value, rounded here by the same rule the citation checker uses
(app/citations): half-up to the decimals shown.

Formatting (by field name, then by the metric's unit):
  * pct_change, overall_pct_change, share_of_change_pct are already percents:
      12.347 -> "12.3%"
  * weight_a, weight_b are shares of the total (ratios): 0.0883 -> "8.8%"
  * unit "ratio": levels become percents (0.0473 -> "4.7%"); changes become
    percentage points (0.0133 -> "1.3 pp")
  * unit "BRL": "R$ 1,234.57" (2 decimals)
  * anything else: whole numbers with thousands separators ("8,003"); other numbers
    with 1 decimal at 10 or more ("11.4"), 2 decimals below 10 ("4.12")
  * percents and pp use 1 decimal, or 2 when the value is under 1 ("0.13 pp")
  * text fields (segment, month, label) are used as they are
Numbers are shown WITHOUT their sign. The answer states direction in words ("fell",
"rose"); the writer sees the sign in its prompt. The checker ignores sign too.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

PERCENT_FIELDS = {"pct_change", "overall_pct_change", "share_of_change_pct"}
SHARE_FIELDS = {"weight_a", "weight_b"}
CHANGE_FIELDS = {"abs_change", "overall_change", "contribution", "rate_effect",
                 "mix_effect", "interaction_effect", "other_segments_contribution",
                 "contributions_sum"}
PATH_PART_RE = re.compile(r"([A-Za-z_]+)|\[(\d+)\]|\.(\d+)(?=\.|$)")


class FieldError(ValueError):
    """A slot names a field that is missing or is not a single value."""


def _parts(path: str) -> list[str | int]:
    parts: list[str | int] = []
    pos = 0
    for m in PATH_PART_RE.finditer(path):
        if m.start() not in (pos, pos + 1):  # allow one "." between parts
            raise FieldError(f"bad field path {path!r}")
        name, idx, dot_idx = m.groups()
        parts.append(name if name else int(idx or dot_idx))
        pos = m.end()
    if not parts or pos != len(path):
        raise FieldError(f"bad field path {path!r}")
    return parts


def resolve(result: dict[str, Any], path: str) -> str | int | float:
    """The value at `path` ("value", "segments[0].segment", "segments.0.segment")."""
    node: Any = result
    for part in _parts(path):
        try:
            node = node[part]
        except (KeyError, IndexError, TypeError):
            raise FieldError(f"no field {path!r} in this result") from None
    if isinstance(node, bool) or not isinstance(node, (str, int, float)):
        raise FieldError(f"field {path!r} is not a single number or text")
    return node


def leaf_name(path: str) -> str:
    return next(p for p in reversed(_parts(path)) if isinstance(p, str))


def round_half_up(value: float, decimals: int) -> Decimal:
    q = Decimal(1).scaleb(-decimals)
    return abs(Decimal(str(value))).quantize(q, rounding=ROUND_HALF_UP)


def _percent(value: float, suffix: str = "%") -> str:
    decimals = 1 if abs(value) >= 1 else 2
    return f"{round_half_up(value, decimals):,}{suffix}"


def _plain(value: float) -> str:
    if float(value).is_integer():
        return f"{round_half_up(value, 0):,}"
    return f"{round_half_up(value, 1 if abs(value) >= 10 else 2):,}"


def format_value(value: str | int | float, field: str, unit: str | None) -> str:
    """Display text for one result value (see the module docstring)."""
    if isinstance(value, str):
        return value
    name = leaf_name(field)
    if name in PERCENT_FIELDS:
        return _percent(value)
    if name in SHARE_FIELDS:
        return _percent(value * 100)
    if unit == "ratio":
        return _percent(value * 100, " pp" if name in CHANGE_FIELDS else "%")
    if unit == "BRL":
        return f"R$ {round_half_up(value, 2):,}"
    return _plain(value)
