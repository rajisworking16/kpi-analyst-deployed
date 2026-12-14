"""Tier 1 replay: recorded model outputs (evals/recorded/*.json) go back through the
planner parser, the tools, the renderer and the citation checker on the fixture DB.
The same plan, query ids, draft and citation verdict must come out.

This catches changes to the deterministic code that would change what an answer says
or whether it passes, without calling a model. It says nothing about model quality.
Recordings come from scripts/record_llm_outputs.py (real model, `db: fixture`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.catalogue import load_catalogue
from app.db.connect import connect_read_only
from app.llm.fake import ScriptedLLM
from app.pipeline import answer_question
from app.tools import ToolContext
from evals.runner import database_for
from evals.sets import load_tuning
from scripts.record_llm_outputs import summary

RECORDED = sorted((Path(__file__).resolve().parents[1] / "evals" / "recorded").glob("*.json"))
TUNING = {q.id: q for q in load_tuning()}


def test_recordings_exist_and_are_labelled():
    assert RECORDED, "no recordings; run scripts/record_llm_outputs.py"
    for path in RECORDED:
        rec = json.loads(path.read_text())
        assert rec["db"] == "fixture"
        assert rec["source"] in ("ollama", "groq", "handwritten")
        assert rec["id"] in TUNING, f"{path.name}: recordings may only use tuning questions"


@pytest.mark.parametrize("path", RECORDED, ids=lambda p: p.stem)
def test_replay_reproduces_recorded_answer(path, fixture_db_path, tmp_path):
    rec = json.loads(path.read_text())
    q = TUNING[rec["id"]]
    db = database_for(q, fixture_db_path, tmp_path)
    con = connect_read_only(db)
    try:
        llm = ScriptedLLM([rec["planner_raw"], *rec["writer_raw"]])
        answer = answer_question(q.question, ToolContext(con, load_catalogue()), llm,
                                 month=rec["month"]).to_dict()
    finally:
        con.close()
    assert summary(answer) == rec["expected"]
