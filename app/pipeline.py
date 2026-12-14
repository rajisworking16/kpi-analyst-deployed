"""One question end to end: plan -> run tools -> write -> check citations.

    question --planner(LLM)--> Plan | Refusal
    Plan --tools (catalogue SQL only)--> QueryRecords
    QueryRecords --writer(LLM)--> claims --renderer--> draft with [q:<id>] markers
    draft --citation checker (deterministic)--> CitationReport
    draft --verify (app/citations/verify.py)--> shown draft: sentences with an
          unverified number or a bad citation are removed (kept for reviewers)

The writer retries once if its output can't be rendered, then gives a fixed
"couldn't phrase this" text (writer_failed=True). The renderer places every number
from a stored result, so the checker should always pass; it runs anyway, and a
failure is kept on the Answer (approval needs a pass), never hidden.

The Answer keeps everything a reviewer needs (plan, records, draft, citation report,
raw LLM outputs, timings). It is not shown to stakeholders until approved
(app/approvals).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.citations import CitationReport, check_draft
from app.citations.verify import verify_draft
from app.llm.client import LLM
from app.planner import Plan, Refusal, plan
from app.tools import TOOLS, QueryRecord, ToolContext, ToolError
from app.writer import refusal_text, write


@dataclass
class Answer:
    question: str
    month: str
    draft: str
    citation: CitationReport
    plan: dict[str, Any] | None = None
    refusal: dict[str, Any] | None = None
    records: list[QueryRecord] = field(default_factory=list)
    tool_errors: list[str] = field(default_factory=list)
    llm_raw: dict[str, Any] = field(default_factory=dict)
    timings: dict[str, float] = field(default_factory=dict)
    model: str = ""
    writer_failed: bool = False
    writer_errors: list[str] = field(default_factory=list)
    # The draft as written, before verification removed anything, and its verdict.
    # Evals score this one, so verification can't hide a writer mistake.
    draft_written: str = ""
    citation_written: CitationReport | None = None
    removed_sentences: list[str] = field(default_factory=list)

    @property
    def refused(self) -> bool:
        return self.refusal is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question, "month": self.month, "draft": self.draft,
            "citation": self.citation.to_dict(), "plan": self.plan, "refusal": self.refusal,
            "records": [r.model_dump() for r in self.records],
            "tool_errors": self.tool_errors, "llm_raw": self.llm_raw,
            "timings": self.timings, "model": self.model,
            "writer_failed": self.writer_failed, "writer_errors": self.writer_errors,
            "draft_written": self.draft_written or self.draft,
            "citation_written": (self.citation_written or self.citation).to_dict(),
            "removed_sentences": self.removed_sentences,
        }


def latest_month(ctx: ToolContext) -> str:
    """The newest order month in the data; used when the question gives no context."""
    row = ctx.db.execute("SELECT MAX(order_month) FROM order_lines").fetchone()
    assert row is not None  # an aggregate always returns one row
    return row[0]


def run_plan(ctx: ToolContext, p: Plan) -> tuple[list[QueryRecord], list[str]]:
    """Run each tool call; collect records and the errors of calls that failed."""
    records, errors = [], []
    for call in p.calls:
        try:
            records.append(TOOLS[call.tool](ctx, **call.args))
        except ToolError as e:
            errors.append(f"{call.tool}: {e}")
    unique = {r.query_id: r for r in records}  # same call twice -> one record
    return list(unique.values()), errors


def _refused(question, month, refusal, ctx, llm, raw, timings) -> Answer:
    draft = refusal_text(refusal, ctx.catalogue)
    return Answer(question, month, draft, check_draft(draft, {}),
                  refusal=refusal.model_dump(), llm_raw=raw, timings=timings, model=llm.model)


def answer_question(
    question: str, ctx: ToolContext, llm: LLM, month: str | None = None
) -> Answer:
    start = time.perf_counter()
    month = month or latest_month(ctx)
    planned = plan(llm, ctx.catalogue, question, month)
    raw: dict[str, Any] = {"planner": planned.raw, "writer": []}
    timings = {"planner_s": planned.latency_s}

    if isinstance(planned.outcome, Refusal):
        timings["total_s"] = time.perf_counter() - start
        return _refused(question, month, planned.outcome, ctx, llm, raw, timings)

    records, errors = run_plan(ctx, planned.outcome)
    if not records:
        refusal = Refusal(category="tool_error", reason="; ".join(errors)[:500])
        timings["total_s"] = time.perf_counter() - start
        answer = _refused(question, month, refusal, ctx, llm, raw, timings)
        answer.plan, answer.tool_errors = planned.outcome.model_dump(), errors
        return answer

    by_id = {r.query_id: r for r in records}
    written = write(llm, question, records)
    raw["writer"] = written.raw
    timings["writer_s"] = written.latency_s
    report = check_draft(written.draft, by_id)
    verified = verify_draft(written.draft, by_id, report)

    timings["total_s"] = time.perf_counter() - start
    return Answer(question, month, verified.draft, verified.report,
                  plan=planned.outcome.model_dump(), records=records, tool_errors=errors,
                  llm_raw=raw, timings=timings, model=llm.model,
                  writer_failed=written.failed, writer_errors=written.errors,
                  draft_written=written.draft, citation_written=report,
                  removed_sentences=verified.removed)
