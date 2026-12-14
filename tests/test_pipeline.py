"""End-to-end pipeline on the fixture with scripted LLM replies (no real model)."""

from __future__ import annotations

import json

import pytest

from app.catalogue import load_catalogue
from app.llm.fake import ScriptedLLM
from app.pipeline import answer_question, latest_month
from app.tools import ToolContext, get_metric
from app.writer import COULDNT_PHRASE


@pytest.fixture()
def ctx(fixture_con) -> ToolContext:
    return ToolContext(fixture_con, load_catalogue())


PLAN_REVENUE = json.dumps({"action": "call", "calls": [
    {"tool": "get_metric", "args": {"metric": "revenue", "month": "2018-05"}}]})


def writer_reply(query_id: str) -> str:
    return json.dumps({"claims": [{"type": "level", "q_id": query_id}]})


def test_answer_with_rendered_numbers_passes(ctx):
    rec = get_metric(ctx, "revenue", "2018-05")
    answer = answer_question("What was revenue?", ctx,
                             ScriptedLLM([PLAN_REVENUE, writer_reply(rec.query_id)]),
                             month="2018-05")
    assert answer.draft.endswith(f"[q:{rec.query_id}].")
    assert f"R$ {rec.result['value']:,.2f}" in answer.draft
    assert not answer.refused and not answer.writer_failed
    assert answer.citation.passed and answer.citation.total_numbers == 1
    assert [r.query_id for r in answer.records] == [rec.query_id]


def test_writer_off_the_menu_is_retried_once(ctx):
    rec = get_metric(ctx, "revenue", "2018-05")
    off_menu = json.dumps({"claims": [{"type": "change", "q_id": rec.query_id}]})
    llm = ScriptedLLM([PLAN_REVENUE, off_menu, writer_reply(rec.query_id)])
    answer = answer_question("What was revenue?", ctx, llm, month="2018-05")
    assert answer.citation.passed and not answer.writer_failed
    assert "allows only level" in llm.calls[-1][1]  # the retry prompt said what was wrong
    assert len(answer.llm_raw["writer"]) == 2


def test_writer_failing_twice_is_reported_not_hidden(ctx):
    raw = '{"id": "x", "tool": "get_metric", "result": {"value": 1}}'
    answer = answer_question("What was revenue?", ctx, ScriptedLLM([PLAN_REVENUE, raw, raw]),
                             month="2018-05")
    assert answer.writer_failed and len(answer.writer_errors) == 2
    assert answer.draft == COULDNT_PHRASE
    assert answer.to_dict()["writer_failed"] is True


def test_refusal_uses_fixed_text_and_no_writer_call(ctx):
    llm = ScriptedLLM(['{"action": "refuse", "category": "out_of_catalogue", '
                       '"reason": "profit needs 12 cost columns"}'])
    answer = answer_question("What was profit?", ctx, llm, month="2018-05")
    assert answer.refused and answer.citation.passed
    assert "12" not in answer.draft  # the model's free-text reason is not shown
    assert len(llm.calls) == 1


def test_every_tool_call_failing_becomes_tool_error_refusal(ctx):
    plan = json.dumps({"action": "call", "calls": [
        {"tool": "get_metric", "args": {"metric": "profit", "month": "2018-05"}}]})
    answer = answer_question("Profit?", ctx, ScriptedLLM([plan]), month="2018-05")
    assert answer.refused and answer.refusal["category"] == "tool_error"
    assert answer.tool_errors and "unknown metric" in answer.tool_errors[0]


def test_sql_in_plan_never_reaches_the_database(ctx):
    plan = json.dumps({"action": "call", "calls": [{"tool": "get_metric", "args": {
        "metric": "revenue'; DROP TABLE orders; --", "month": "2018-05"}}]})
    answer = answer_question("x", ctx, ScriptedLLM([plan]), month="2018-05")
    assert answer.refusal["category"] == "tool_error"
    assert ctx.con.execute("SELECT COUNT(*) FROM orders").fetchone()[0] > 0


def test_month_defaults_to_latest_in_data(ctx):
    assert latest_month(ctx) == "2018-06"
    answer = answer_question("?", ctx, ScriptedLLM(
        ['{"action": "refuse", "category": "unclear", "reason": "?"}']))
    assert answer.month == "2018-06"
