"""Record real model outputs on the CI fixture, for the Tier 1 replay test.

    python -m scripts.record_llm_outputs            # needs Ollama running

For each TUNING question (evals/golden.yaml only; this script never reads the holdout
set), build the synthetic fixture DB (plus the question's scenario, if any), run the
real pipeline, and save the raw planner and writer outputs with what they produced to
evals/recorded/<id>.json. Each file is labelled `db: fixture` and
`source: <provider>`, so nobody mistakes it for a run on real data.

The replay test (tests/test_replay.py) feeds these raw outputs back through the
planner parser, the tools, the renderer and the citation checker, and checks that the
same plan, query ids, draft and citation verdict come out. It measures nothing about
model quality; that is Tier 2 (scripts/run_evals.py).
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app.catalogue import load_catalogue
from app.config import Settings
from app.db.connect import connect_read_only
from app.llm import make_llm
from app.pipeline import answer_question
from app.tools import ToolContext
from evals.runner import database_for
from evals.sets import load_tuning
from scripts.run_evals import _run
from tests.fixtures.make_fixture import SEED, build_fixture

RECORDED_DIR = Path("evals/recorded")


def summary(answer: dict) -> dict:
    """The parts of an answer the replay test compares."""
    return {
        "refused": answer["refusal"] is not None,
        "refusal_category": (answer["refusal"] or {}).get("category"),
        "plan": answer["plan"],
        "query_ids": [r["query_id"] for r in answer["records"]],
        "draft": answer["draft"],
        "citation": {k: answer["citation"][k]
                     for k in ("passed", "total_numbers", "unsupported_numbers")},
    }


def main(argv: list[str] | None = None) -> int:
    only = set(argv if argv is not None else sys.argv[1:])
    settings = Settings.from_env()
    llm = make_llm(settings)
    RECORDED_DIR.mkdir(parents=True, exist_ok=True)
    sha = _run(["git", "rev-parse", "HEAD"])
    with tempfile.TemporaryDirectory() as tmp:
        base = build_fixture(Path(tmp) / "fixture.duckdb")
        for q in load_tuning():
            if only and q.id not in only:
                continue
            db = database_for(q, base, Path(tmp))
            con = connect_read_only(db)
            try:
                answer = answer_question(q.question, ToolContext(con, load_catalogue()), llm,
                                         month=q.month).to_dict()
            finally:
                con.close()
            record = {
                "id": q.id, "question": q.question, "month": q.month,
                "source": getattr(llm, "provider", "unknown"), "model": llm.model,
                "db": "fixture", "fixture_seed": SEED,
                "scenario_injected": q.scenario is not None,
                "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "git_sha": sha,
                "planner_raw": answer["llm_raw"]["planner"],
                "writer_raw": answer["llm_raw"]["writer"],
                "expected": summary(answer),
            }
            (RECORDED_DIR / f"{q.id}.json").write_text(json.dumps(record, indent=1))
            print(f"{q.id}: refused={record['expected']['refused']} "
                  f"passed={record['expected']['citation']['passed']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
