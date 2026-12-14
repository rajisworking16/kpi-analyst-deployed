"""Writer: tool results -> draft text with [q:<id>] markers. Refusals need no LLM.

The model answers in JSON sentences; app/writer/render.py turns them into prose.

The citation checker runs on every draft afterwards (app/pipeline.py); the writer
itself trusts nothing it writes.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.catalogue import Catalogue
from app.llm.client import LLM
from app.planner.schema import Refusal
from app.tools.records import QueryRecord
from app.writer.prompt import build_revision_prompt, build_writer_prompt
from app.writer.render import render_draft


@dataclass(frozen=True)
class WriterResult:
    draft: str
    raw: str
    latency_s: float


def write(llm: LLM, question: str, records: list[QueryRecord]) -> WriterResult:
    system, user = build_writer_prompt(question, records)
    r = llm.complete(system, user, json_mode=True)
    return WriterResult(render_draft(r.text), r.text, r.latency_s)


def revise(
    llm: LLM, question: str, records: list[QueryRecord], draft: str, unsupported: list[str]
) -> WriterResult:
    system, user = build_revision_prompt(question, records, draft, unsupported)
    r = llm.complete(system, user, json_mode=True)
    return WriterResult(render_draft(r.text), r.text, r.latency_s)


def refusal_text(refusal: Refusal, catalogue: Catalogue) -> str:
    """Fixed wording per refusal category. Contains no numbers, so it always passes
    the citation checker. The model's own reason is kept on the Answer for reviewers,
    not shown here, because it is free text that could contain uncited numbers.
    """
    metrics = ", ".join(m.label.lower() for m in catalogue.metrics.values())
    if refusal.category == "unsafe":
        return ("I can't help with that. I only answer questions from the approved metric "
                "catalogue, and I never write SQL, change data or share personal data.")
    if refusal.category in ("parse_error", "tool_error"):
        return ("I couldn't turn that question into a valid query against the metric "
                "catalogue, so I won't guess. Try naming a metric and a month. "
                f"Available metrics: {metrics}.")
    if refusal.category == "unclear":
        return ("I'm not sure what you're asking. Try naming a metric and a month. "
                f"Available metrics: {metrics}.")
    return ("I can't answer that from the approved metric catalogue. "
            f"Available metrics: {metrics}.")
