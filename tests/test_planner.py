"""Planner output parsing and prompt building. Deterministic; no model runs."""

from __future__ import annotations

import json

import pytest

from app.catalogue import load_catalogue
from app.planner import Plan, Refusal, parse_plan
from app.planner.prompt import build_planner_prompt, previous_month


def call(tool: str, **args) -> str:
    return json.dumps({"action": "call", "calls": [{"tool": tool, "args": args}]})


def test_parses_a_tool_call():
    out = parse_plan(call("get_metric", metric="revenue", month="2018-05"))
    assert isinstance(out, Plan) and out.calls[0].args["metric"] == "revenue"


def test_parses_a_refusal():
    out = parse_plan('{"action": "refuse", "category": "out_of_catalogue", "reason": "no"}')
    assert isinstance(out, Refusal) and out.category == "out_of_catalogue"


def test_strips_markdown_fences():
    raw = "```json\n" + call("list_metrics") + "\n```"
    assert isinstance(parse_plan(raw), Plan)


@pytest.mark.parametrize("raw", [
    "not json",
    "[1, 2]",
    '{"action": "answer", "text": "revenue was 5"}',
    call("run_sql", query="SELECT 1"),
    call("get_metric", metric="revenue", month="2018-05", sql="SELECT * FROM orders"),
    call("get_metric", metric="revenue"),  # missing month
    json.dumps({"action": "call", "calls": [], }),
    json.dumps({"action": "call", "calls": [{"tool": "list_metrics", "args": {}}],
                "sql": "DROP TABLE orders"}),
    '{"action": "refuse", "category": "parse_error", "reason": "x"}',
    json.dumps({"action": "call", "calls": [{"tool": "list_metrics", "args": {}}] * 9}),
])
def test_invalid_output_becomes_parse_error_refusal(raw):
    out = parse_plan(raw)
    assert isinstance(out, Refusal) and out.category == "parse_error"


def test_previous_month_wraps_year():
    assert previous_month("2018-01") == "2017-12"
    assert previous_month("2018-05") == "2018-04"


def test_prompt_lists_every_metric_and_the_months():
    system, user = build_planner_prompt(load_catalogue(), 'Why did "AOV" fall?', "2018-05")
    for name in load_catalogue().metrics:
        assert name in system
    assert "current month is 2018-05" in system and "previous month is 2018-04" in system
    assert user == 'Q: Why did \\"AOV\\" fall?'


def test_prompt_renders_catalogue_synonyms_and_grain():
    cat = load_catalogue()
    system, _ = build_planner_prompt(cat, "q", "2017-11")
    for name, m in cat.metrics.items():
        for term in m.also_called:
            assert term in system, (name, term)
    for name, d in cat.dimensions.items():
        for term in d.also_called:
            assert term in system, (name, term)
    assert "grain: month" in system
    assert "weekly, daily" in system
