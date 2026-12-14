"""The eval runner end to end on the fixture, with a scripted model (no Ollama)."""

from __future__ import annotations

import json

from app.llm.fake import ScriptedLLM
from evals.runner import failed_row, run_question
from evals.scoring import aggregate
from evals.sets import load_tuning
from scripts.run_evals import markdown_summary, v1_comparison

REFUSE = '{"action": "refuse", "category": "out_of_catalogue", "reason": "no cost data"}'


def by_id(qid: str):
    return next(q for q in load_tuning() if q.id == qid)


def test_metric_question_scores_value_from_expected_call(fixture_db_path, tmp_path):
    q = by_id("v2_t01_revenue_month")
    plan = json.dumps({"action": "call", "calls": [{"tool": "get_metric", "args": {
        "metric": "revenue", "month": "2018-05"}}]})
    # First run only to learn the record id and value on the fixture.
    probe = run_question(q, fixture_db_path, ScriptedLLM([plan, "x", "x"]), tmp_path)
    rec = probe["answer"]["records"][0]
    writer = json.dumps({"claims": [{"type": "level", "q_id": rec["query_id"]}]})
    row = run_question(q, fixture_db_path, ScriptedLLM([plan, writer]), tmp_path)
    assert row["error"] is None
    assert row["value_match"] and row["tool_match"] and row["citation_passed"]


def test_why_question_runs_on_injected_copy_and_cleans_up(fixture_db_path, tmp_path):
    q = by_id("v1_s04_regional_delivery_delay")
    calls = [{"tool": "breakdown_change", "args": {"metric": "late_rate", "month_a": "2018-04",
              "month_b": "2018-05", "dimension": "customer_state"}}]
    plan = json.dumps({"action": "call", "calls": calls})
    probe = run_question(q, fixture_db_path, ScriptedLLM([plan, "x", "x"]), tmp_path)
    qid = probe["answer"]["records"][0]["query_id"]
    writer = json.dumps({"claims": [{"type": "breakdown", "q_id": qid}]})
    row = run_question(q, fixture_db_path, ScriptedLLM([plan, writer]), tmp_path)
    assert row["error"] is None and row["hit1"] in (0.0, 1.0)  # scored as a why question
    mg = next(seg for seg in row["answer"]["records"][0]["result"]["segments"]
              if seg["segment"] == "MG")
    assert mg["value_b"] > mg["value_a"]  # the planted MG delay is in the copy it ran on
    assert not list(tmp_path.glob("*.duckdb"))  # scenario copy removed


def test_refusal_question(fixture_db_path, tmp_path):
    row = run_question(by_id("v2_t08_refuse_margin"), fixture_db_path, ScriptedLLM([REFUSE]),
                       tmp_path)
    assert row["refused"] and row["correct"]


def test_model_crash_is_a_counted_failure(fixture_db_path, tmp_path):
    q = by_id("v1_s01_category_demand_drop")
    row = run_question(q, fixture_db_path, ScriptedLLM([]), tmp_path)  # no replies -> crash
    assert row["error"] and row["hit3"] == 0.0 and not row["correct"]
    assert row == {**failed_row(q, row["error"])}


def test_summary_and_v1_table(fixture_db_path, tmp_path):
    rows = [run_question(by_id("v2_t08_refuse_margin"), fixture_db_path,
                         ScriptedLLM([REFUSE]), tmp_path)]
    agg = aggregate(rows)
    result = {"splits": {"holdout": agg, "tuning": agg}, "v1_comparison": v1_comparison(rows),
              "model": "scripted", "hardware": "test", "git_sha": "abcdef0123",
              "timestamp": "t"}
    text = markdown_summary(result)
    assert "Holdout (headline)" in text and "v1 questions (tuning set)" in text
