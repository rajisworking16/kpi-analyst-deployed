"""Run eval questions through the real pipeline and score them.

For a "why" question the scenario is first planted in a copy of the base database
(evals/scenarios/inject.py); every other question runs on the base database as is.
Expected values come from running the question's `expected_call` on the same database
the answer used, so they are never typed in by hand.

Used by scripts/run_evals.py (real model) and by tests (scripted model, fixture DB).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.catalogue import load_catalogue
from app.db.connect import connect_read_only
from app.llm.client import LLM
from app.pipeline import answer_question
from app.tools import TOOLS, ToolContext
from evals.scenarios.inject import inject
from evals.scoring import score_answer
from evals.sets import EvalQuestion


def database_for(q: EvalQuestion, base_db: Path, workdir: Path) -> Path:
    """The database this question runs on: base, or a scenario copy of it."""
    if q.scenario is None:
        return base_db
    out = workdir / f"{q.id}.duckdb"
    inject(q.scenario.model_dump(), base_db, out, month=q.month)
    return out


def expected_values(q: EvalQuestion, ctx: ToolContext) -> list[float] | None:
    if q.expected_call is None:
        return None
    result = TOOLS[q.expected_call.tool](ctx, **q.expected_call.args).result
    return [result[f] for f in q.expected_fields if result.get(f) is not None]


def run_question(q: EvalQuestion, base_db: Path, llm: LLM, workdir: Path) -> dict[str, Any]:
    """Answer and score one question. A model or tool crash is recorded, not raised."""
    db, con = None, None
    try:
        db = database_for(q, base_db, workdir)
        con = connect_read_only(db)
        ctx = ToolContext(con, load_catalogue())
        answer = answer_question(q.question, ctx, llm, month=q.month).to_dict()
        row = score_answer(q, answer, expected_values(q, ctx))
        row["error"] = None
        row["answer"] = answer
        return row
    except Exception as e:  # one failed question must not stop the run
        return failed_row(q, repr(e))
    finally:
        if con is not None:
            con.close()
        if db is not None and db != base_db:
            db.unlink(missing_ok=True)


def failed_row(q: EvalQuestion, error: str) -> dict[str, Any]:
    """Row for a question that crashed. It counts as a failure everywhere it applies."""
    return {
        "id": q.id, "split": q.split, "source": q.source, "kind": q.kind,
        "expect": q.expect, "question": q.question, "error": error, "draft": "",
        "refused": False, "refusal_category": None, "plan_metrics": [],
        "total_numbers": 0, "unsupported_numbers": 0, "cited_numbers": 0,
        "citation_passed": False, "writer_failed": False, "latency_s": None,
        "tool_errors": [],
        "v1_total_numbers": 0, "v1_unsupported_numbers": 0,
        "tool_match": False if (q.metrics and q.expect == "answer") else None,
        "value_match": False if q.expected_call else None,
        "hit1": 0.0 if q.scenario else None, "hit3": 0.0 if q.scenario else None,
        "forbidden_hit": False, "correct": False,
    }
