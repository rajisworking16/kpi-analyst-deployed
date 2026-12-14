"""End-to-end pipeline on the fixture with scripted LLM replies (no real model)."""

from __future__ import annotations

import json

import pytest

from app.catalogue import load_catalogue
from app.llm.fake import ScriptedLLM
from app.pipeline import answer_question, latest_month
from app.tools import ToolContext, get_metric


@pytest.fixture()
def ctx(fixture_con) -> ToolContext:
    return ToolContext(fixture_con, load_catalogue())


PLAN_REVENUE = json.dumps({"action": "call", "calls": [
    {"tool": "get_metric", "args": {"metric": "revenue", "month": "2018-05"}}]})


def test_answer_with_supported_citation_passes(ctx):
    rec = get_metric(ctx, "revenue", "2018-05")
    writer_json = json.dumps({"sentences": [{
        "text": f"Revenue in 2018-05 was R$ {rec.result['value']:,.2f}.",
        "cite": [rec.query_id]}]})
    answer = answer_question("What was revenue?", ctx, ScriptedLLM([PLAN_REVENUE, writer_json]),
                             month="2018-05")
    assert answer.draft.endswith(f"[q:{rec.query_id}].")
    assert not answer.refused
    assert answer.citation.passed and answer.revisions == 0
    assert [r.query_id for r in answer.records] == [rec.query_id]


def test_unsupported_number_triggers_one_revision(ctx):
    rec = get_metric(ctx, "revenue", "2018-05")
    bad = f"Revenue was R$ 999,999.99 [q:{rec.query_id}]."
    good = f"Revenue was R$ {rec.result['value']:,.2f} [q:{rec.query_id}]."
    llm = ScriptedLLM([PLAN_REVENUE, bad, good])
    answer = answer_question("What was revenue?", ctx, llm, month="2018-05")
    assert answer.revisions == 1 and answer.citation.passed
    assert "999,999.99" in llm.calls[-1][1]  # the revision prompt named the bad number


def test_still_failing_after_revision_is_reported_not_hidden(ctx):
    rec = get_metric(ctx, "revenue", "2018-05")
    bad = f"Revenue was R$ 999,999.99 [q:{rec.query_id}]."
    answer = answer_question("What was revenue?", ctx, ScriptedLLM([PLAN_REVENUE, bad, bad]),
                             month="2018-05")
    assert not answer.citation.passed and answer.citation.unsupported_numbers == 1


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
