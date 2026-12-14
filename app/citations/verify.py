"""Post-generation verification: drop every sentence the checker can't verify.

The checker (app/citations/checker.py) says which numbers in a draft are unsupported
and which citations point at no result. This step acts on that verdict, so no
unverified number reaches a reader:

  * A sentence with an unsupported number, or with a citation of an id that isn't
    in the run, is removed from the shown answer and kept in `removed` for reviewers.
  * If nothing with a number is left, the answer says it couldn't verify the figures
    (NOTHING_VERIFIED) instead of stating one.

Deterministic, no LLM (hard rule 3). The evals score the draft BEFORE this step
(evals/scoring.py), so removing a bad sentence never hides a writer mistake from the
unsupported-number rate.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.citations.checker import CitationReport, check_draft
from app.citations.numbers import citations_in, extract_numbers, split_sentences
from app.tools.records import QueryRecord

NOTHING_VERIFIED = ("I couldn't verify any figure for this question against the query "
                    "results, so I'm not stating one. A reviewer can see the query results "
                    "under Sources.")


@dataclass
class Verified:
    draft: str  # what may be shown: every number in it is verified
    report: CitationReport  # checker verdict on `draft`
    removed: list[str] = field(default_factory=list)  # sentences dropped, for reviewers


def verify_draft(draft: str, records: dict[str, QueryRecord],
                 report: CitationReport | None = None) -> Verified:
    report = report or check_draft(draft, records)
    if report.passed:
        return Verified(draft, report)
    bad = {n.sentence for n in report.numbers if not n.supported}
    sentences = split_sentences(draft)
    for i, sentence in enumerate(sentences):
        if any(q not in records for q in citations_in(sentence)):
            bad.add(i)
    kept = [s for i, s in enumerate(sentences) if i not in bad]
    removed = [s for i, s in enumerate(sentences) if i in bad]
    if not any(extract_numbers(s) for s in kept):
        kept = [NOTHING_VERIFIED]
    shown = " ".join(s.strip() for s in kept)
    return Verified(shown, check_draft(shown, records), removed)
