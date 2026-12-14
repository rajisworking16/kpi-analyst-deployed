"""One question end to end: plan -> run tools -> write -> check citations.

    question --planner(LLM)--> Plan | Refusal
    Plan --tools (catalogue SQL only)--> QueryRecords
    QueryRecords --writer(LLM)--> draft with [q:<id>] markers
    draft --citation checker (deterministic)--> CitationReport
    if the check fails: one revision attempt, then check again

The Answer keeps everything a reviewer needs (plan, records, draft, citation report,
raw LLM outputs, timings). It is not shown to stakeholders until approved
(app/approvals).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.citations import CitationReport, check_draft
from app.llm.client import LLM
from app.planner import Plan, Refusal, plan
from app.tools import TOOLS, QueryRecord, ToolContext, ToolError
from app.writer import refusal_text, revise, write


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
    revisions: int = 0

    @property
    def refused(self) -> bool:
        return self.refusal is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question, "month": self.month, "draft": self.draft,
            "citation": self.citation.to_dict(), "plan": self.plan, "refusal": self.refusal,
            "records": [r.model_dump() for r in self.records],
            "tool_errors": self.tool_errors, "llm_raw": self.llm_raw,
            "timings": self.timings, "model": self.model, "revisions": self.revisions,
        }


def latest_month(ctx: ToolContext) -> str:
    """The newest order month in the data; used when the question gives no context."""
    return ctx.con.execute("SELECT MAX(order_month) FROM order_lines").fetchone()[0]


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
    question: str, ctx: ToolContext, llm: LLM, month: str | None = None, max_revisions: int = 1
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
    raw["writer"].append(written.raw)
    draft, report = written.draft, check_draft(written.draft, by_id)
    timings["writer_s"] = written.latency_s

    revisions = 0
    while not report.passed and revisions < max_revisions:
        unsupported = [n.text for n in report.numbers if not n.supported]
        unsupported += [f"[q:{q}]" for q in report.invalid_citations]
        rewritten = revise(llm, question, records, draft, unsupported)
        raw["writer"].append(rewritten.raw)
        timings["writer_s"] += rewritten.latency_s
        draft, report = rewritten.draft, check_draft(rewritten.draft, by_id)
        revisions += 1

    timings["total_s"] = time.perf_counter() - start
    return Answer(question, month, draft, report, plan=planned.outcome.model_dump(),
                  records=records, tool_errors=errors, llm_raw=raw, timings=timings,
                  model=llm.model, revisions=revisions)
