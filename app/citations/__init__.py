"""Deterministic citation checker (design rule A). No LLM call anywhere in this package.

The writer may only state numbers that a tool returned, and must cite the query with a
`[q:<id>]` marker. This package checks a draft against the QueryRecords it cites.

THE ROUNDING RULE (the only rule used to decide whether a number is supported):

    A number in the draft is supported if, in the same sentence, it cites a query
    whose result holds a value that equals the draft number after rounding that value
    to the precision the draft shows.

Details, each tested in tests/test_citations.py:
  * Precision = the decimals the draft writes. "12.3" has 1 decimal, "12" has 0.
    Rounding is half-up on the absolute value: stored 0.12345 shown as "12.35%" matches.
  * Percent: a draft number with "%" (or "pp" / "percentage points") matches a stored
    ratio times 100 OR a stored percent as is. So "12.3%" matches 0.12347 (ratio) and
    12.347 (percent).
  * Scale words: "1.2k", "1.2 thousand", "3.4M", "3.4 million", "2bn" mean the draft
    shows 1 decimal at that scale: "1.2k" matches 1234.5 (1234.5 / 1000 rounds to 1.2).
  * Thousands separators and currency are ignored: "R$ 1,234.56" is 1234.56.
  * Sign is not compared. Prose states direction in words ("fell by 12.3%"), so
    "12.3" and "-12.3" both match a stored -12.3. The direction word is not checked.
  * Not treated as metric numbers (skipped, never flagged):
      - years 1900-2100 written as bare 4-digit integers ("in 2018")
      - dates and months ("2018-05", "2018-05-14", "May 14")
      - query markers ("[q:3fa9c2d1]") and long hex ids (seller ids)
      - list numbering at the start of a line ("1. ", "2) ")
      - bare integers 0-10 with no %, decimals or scale ("top 3 segments")
  * A number in a sentence with no valid citation is unsupported.
  * A citation of an id that is not in the run's records is invalid; the draft fails.
"""

from app.citations.checker import CheckedNumber, CitationReport, check_draft
from app.citations.numbers import DraftNumber, extract_numbers

__all__ = ["CheckedNumber", "CitationReport", "DraftNumber", "check_draft", "extract_numbers"]
