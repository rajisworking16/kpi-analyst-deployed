"""Find the numbers in a draft, and the [q:<id>] citations in each sentence.

Pure text processing. The rules for what counts as a number (and what is skipped:
years, dates, ids, list numbering, small bare integers) are listed in the package
docstring (app/citations/__init__.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

CITATION_RE = re.compile(r"\[q:([A-Za-z0-9_]+)\]")
SCALES = {"k": 3, "thousand": 3, "m": 6, "mn": 6, "million": 6, "bn": 9, "billion": 9}

NUMBER_RE = re.compile(
    r"(?<![\w.])"
    r"(?P<sign>[-−])?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<suffix>\s?%|\s?(?:pp|percentage points?)\b"
    r"|\s?(?:k|K|M|mn|bn|thousand|million|billion)\b)?"
    r"(?![\w])"
)

# Spans replaced by spaces before numbers are read.
SKIP_PATTERNS = [
    CITATION_RE,
    re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b"),  # 2018-05, 2018-05-14
    re.compile(r"\b[0-9a-f]{16,}\b"),  # seller / product ids
    re.compile(r"(?m)^\s*\d+[.)]\s"),  # list numbering
    re.compile(
        r"\b(?:January|February|March|April|May|June|July|August|September|October|"
        r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+"
        r"\d{1,2}\b(?!\.\d)(?!,\d{3})"
    ),  # May 14
]
SMALL_INT_MAX = 10
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class DraftNumber:
    text: str  # as written, e.g. "R$ 1,234.5" -> "1,234.5"
    magnitude: Decimal  # absolute value at the written scale: "1.2k" -> 1.2
    decimals: int  # decimals shown
    scale_exp: int  # 3 for k, 6 for M, 0 otherwise
    is_percent: bool  # "%" or percentage points


def _blank(text: str, pattern: re.Pattern) -> str:
    return pattern.sub(lambda m: " " * len(m.group(0)), text)


def extract_numbers(text: str) -> list[DraftNumber]:
    """Every metric-like number in `text`, in order."""
    clean = text
    for pattern in SKIP_PATTERNS:
        clean = _blank(clean, pattern)
    out = []
    for m in NUMBER_RE.finditer(clean):
        digits = m.group("digits")
        suffix = (m.group("suffix") or "").strip().lower()
        is_percent = suffix in ("%", "pp") or suffix.startswith("percentage")
        scale_exp = SCALES.get(suffix, 0)
        plain = digits.replace(",", "")
        is_bare_int = not is_percent and scale_exp == 0 and "." not in digits
        if is_bare_int and "," not in digits:
            value = int(plain)
            if 1900 <= value <= 2100 or value <= SMALL_INT_MAX:
                continue  # a year, or wording like "top 3"
        decimals = len(plain.split(".")[1]) if "." in plain else 0
        out.append(DraftNumber(m.group(0).strip(), Decimal(plain), decimals, scale_exp,
                               is_percent))
    return out


def split_sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_SPLIT_RE.split(text) if s.strip()]


def citations_in(text: str) -> list[str]:
    """Query ids cited in `text`, in order, without duplicates."""
    return list(dict.fromkeys(CITATION_RE.findall(text)))
