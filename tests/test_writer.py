"""Writer: claim-menu validation, value formatting, rendering, retry and fallback.

Deterministic; no model runs. The key property: every claim type, rendered from real
tool results on the fixture, passes the citation checker (rule A by construction).
"""

from __future__ import annotations

import json

import pytest

from app.catalogue import load_catalogue
from app.citations import check_draft, extract_numbers
from app.llm.fake import ScriptedLLM
from app.planner import Refusal
from app.tools import ToolContext, breakdown_change, compare_periods, get_metric
from app.tools.records import QueryRecord
from app.writer import COULDNT_PHRASE, refusal_text, write
from app.writer.claims import WriterOutputError, allowed_types, parse_claims
from app.writer.fields import FieldError, format_value, resolve
from app.writer.prompt import build_writer_prompt
from app.writer.render import render_claims

ID = "3fa9c2d1"
A, B = "2018-04", "2018-05"


def rec(result: dict, tool: str = "get_metric", qid: str = ID) -> QueryRecord:
    return QueryRecord(query_id=qid, tool=tool, args={}, sql=["SELECT 1"], params={},
                       result=result)


REVENUE = rec({"metric": "revenue", "label": "Revenue", "unit": "BRL", "month": "2018-05",
               "value": 977544.694})
RECORDS = {ID: REVENUE}


def claims(*items: dict) -> str:
    return json.dumps({"claims": list(items)})


# --- formatting ---------------------------------------------------------------------

@pytest.mark.parametrize("value,field,unit,shown", [
    (977544.694, "value", "BRL", "R$ 977,544.69"),
    (-47438.385, "overall_change", "BRL", "R$ 47,438.39"),  # half-up, sign dropped
    (0.12347, "value", "ratio", "12.3%"),
    (0.00133, "abs_change", "ratio", "0.13 pp"),  # change in a ratio -> pp
    (0.463839, "segments[0].contribution", "ratio", "46.4 pp"),
    (61.536447, "pct_change", "ratio", "61.5%"),  # already a percent
    (-4.872801, "overall_pct_change", "BRL", "4.9%"),
    (0.088261, "segments[1].weight_a", "BRL", "8.8%"),
    (8003, "value", "count", "8,003"),
    (216.0, "segments[0].contribution", "count", "216"),
    (11.4249, "value", "days", "11.4"),
    (4.12345, "value", "score", "4.12"),
    ("health_beauty", "segments[0].segment", "BRL", "health_beauty"),
])
def test_format_value(value, field, unit, shown):
    assert format_value(value, field, unit) == shown


def test_resolve_paths():
    res = {"value": 1.5, "segments": [{"segment": "SP", "value": 2.0}], "partition": True}
    assert resolve(res, "segments[0].segment") == "SP"
    assert resolve(res, "segments.0.value") == 2.0
    for bad in ("segments[3].value", "nope", "segments", "partition", "value..x", ""):
        with pytest.raises(FieldError):
            resolve(res, bad)


# --- validation ---------------------------------------------------------------------

def test_valid_claims_parse_and_repeats_are_dropped():
    out = parse_claims(claims({"type": "level", "q_id": ID}, {"type": "level", "q_id": ID}),
                       RECORDS)
    assert len(out.claims) == 1


def test_types_allowed_per_tool():
    by_state = rec({"segments": [{"segment": "SP", "value": 1.0}]})
    assert allowed_types(REVENUE) == ["level"]
    assert allowed_types(by_state) == ["segment_value", "list"]
    assert allowed_types(rec({}, tool="compare_periods")) == ["change"]
    assert allowed_types(rec({"overall_change": 1.0}, tool="breakdown_change")) == [
        "change", "breakdown"]
    assert allowed_types(rec({"method": "share"}, tool="breakdown_change")) == ["breakdown"]


@pytest.mark.parametrize("raw,reason", [
    ("not json", "not valid JSON"),
    (json.dumps({"id": ID, "tool": "get_metric", "result": {"value": 1}}), "copy of a query"),
    (json.dumps({"claims": [{"template": "Revenue was {}.", "slots": []}]}), "from the menu"),
    (claims({"type": "headline", "q_id": ID}), "from the menu"),
    (claims({"type": "level", "q_id": "ffffffff"}), "unknown result id"),
    (claims({"type": "change", "q_id": ID}), "allows only level"),
])
def test_invalid_claims_are_rejected_with_a_reason(raw, reason):
    with pytest.raises(WriterOutputError) as e:
        parse_claims(raw, RECORDS)
    assert reason in str(e.value)


def test_segment_and_n_are_checked():
    by_state = {ID: rec({"unit": "BRL", "month": B, "dimension": "customer_state",
                         "segments": [{"segment": "SP", "value": 1.0}]})}
    with pytest.raises(WriterOutputError, match="segments are: SP"):
        parse_claims(claims({"type": "segment_value", "q_id": ID, "segment": "RJ"}), by_state)
    with pytest.raises(WriterOutputError, match="n must be 1 to 5"):
        parse_claims(claims({"type": "list", "q_id": ID, "n": 9}), by_state)
    ok = parse_claims(claims({"type": "segment_value", "q_id": ID, "segment": "sp"}),
                      by_state)
    assert "SP (customer state)" in render_claims(ok, by_state)


# --- rendering ----------------------------------------------------------------------

def test_level_sentence():
    draft = render_claims(parse_claims(claims({"type": "level", "q_id": ID}), RECORDS),
                          RECORDS)
    assert draft == f"Revenue in 2018-05 was R$ 977,544.69 [q:{ID}]."
    assert check_draft(draft, RECORDS).passed


def _bd(concentrated: bool, **extra) -> QueryRecord:
    res = {"label": "Revenue", "unit": "BRL", "dimension": "customer_state",
           "month_a": A, "month_b": B, "method": "additive", "value_a": 100.0,
           "value_b": 80.0, "overall_change": -20.0, "overall_pct_change": -20.0,
           "partition": True, "concentrated": concentrated, "concentration_pp": 30.0,
           "lead": {"segment": "RJ", "contribution": -12.0, "share_of_change_pct": 60.0,
                    "share_of_base_pct": 30.0, "excess_share_pp": 30.0},
           "segments": [{"segment": "RJ", "contribution": -12.0},
                        {"segment": "SP", "contribution": -6.0},
                        {"segment": "MG", "contribution": -2.0}], **extra}
    return rec(res, tool="breakdown_change")


def test_concentrated_breakdown_leads_with_lead_against_base():
    r = {ID: _bd(True)}
    draft = render_claims(parse_claims(claims({"type": "breakdown", "q_id": ID, "n": 2}), r), r)
    assert draft.startswith("By customer state, RJ moved most, a change of R$ 12.00: 60.0% "
                            "of the change, against 30.0% of the base")
    assert "The next largest moves by customer state were SP (R$ 6.00)" in draft
    assert "caus" not in draft and check_draft(draft, r).passed


def test_broad_breakdown_names_no_segment():
    r = {ID: _bd(False)}
    draft = render_claims(parse_claims(claims({"type": "breakdown", "q_id": ID, "n": 3}), r), r)
    assert "the change was broad" in draft and "RJ" not in draft and "SP" not in draft


def test_overlap_is_said():
    r = {ID: _bd(True, partition=False, overlap_note="Segments overlap")}
    draft = render_claims(parse_claims(claims({"type": "breakdown", "q_id": ID}), r), r)
    assert "Segments overlap here" in draft and "of the base" not in draft


def test_change_sentence_uses_direction_words():
    r = {ID: _bd(True)}
    draft = render_claims(parse_claims(claims({"type": "change", "q_id": ID}), r), r)
    assert draft.startswith("Revenue fell from R$ 100.00 in 2018-04 to R$ 80.00 in 2018-05, "
                            "a change of R$ 20.00 (20.0%)")


def test_every_claim_type_on_real_results_passes_the_checker(fixture_con):
    """Rule A by construction: every menu claim on every tool and unit is supported."""
    ctx = ToolContext(fixture_con, load_catalogue())
    records = [get_metric(ctx, m, B) for m in ctx.catalogue.metrics
               if not ctx.catalogue.metrics[m].requires_dimension]
    records += [get_metric(ctx, m, B, dimension=d) for m, d in (
        ("aov", "customer_state"), ("payment_mix_share", "payment_type"),
        ("late_rate", "seller_state"))]
    records += [compare_periods(ctx, m, A, B) for m in ctx.catalogue.metrics
                if not ctx.catalogue.metrics[m].requires_dimension]
    for name, metric in ctx.catalogue.metrics.items():
        for dim in metric.dimensions:
            records.append(breakdown_change(ctx, name, A, B, dim))
    by_id = {r.query_id: r for r in records}
    numbers = 0
    for r in records:
        for t in allowed_types(r):
            claim = {"type": t, "q_id": r.query_id}
            if t in ("list", "breakdown"):
                claim["n"] = 3
            if t == "segment_value":
                claim["segment"] = r.result["segments"][-1]["segment"]
            draft = render_claims(parse_claims(claims(claim), by_id), by_id)
            report = check_draft(draft, by_id)
            assert report.passed, (r.tool, r.args, t, draft)
            numbers += report.total_numbers
    assert numbers > 150


# --- prompt -------------------------------------------------------------------------

def test_prompt_shows_no_values_and_puts_concentrated_first():
    broad = rec({**_bd(False).result, "concentration_pp": 5.0}, tool="breakdown_change",
                qid="aaaaaaaa")
    sharp = rec({**_bd(True).result, "concentration_pp": 40.0}, tool="breakdown_change",
                qid="bbbbbbbb")
    _, user = build_writer_prompt("Why?", [broad, sharp])
    assert user.index("id bbbbbbbb") < user.index("id aaaaaaaa")
    assert "concentrated: yes" in user and "lead segment: RJ" in user
    assert not any(ch.isdigit() for ch in user.split("RESULTS:")[1].replace(
        "aaaaaaaa", "").replace("bbbbbbbb", ""))


def test_prompt_hides_segment_names_with_digits():
    seller = "7d13fca15225358621be4086e1eb0964"
    r = rec({**_bd(True).result, "lead": {"segment": seller, "contribution": -5.0}},
            tool="breakdown_change")
    _, user = build_writer_prompt("Why?", [r])
    assert seller not in user and "lead segment: (an id)" in user


# --- write(): retry and fallback ------------------------------------------------------

GOOD = claims({"type": "level", "q_id": ID})


def test_valid_first_answer_needs_one_call():
    llm = ScriptedLLM([GOOD])
    out = write(llm, "Revenue?", [REVENUE])
    assert not out.failed and out.draft.endswith(f"[q:{ID}].") and len(llm.calls) == 1


def test_tool_record_is_rejected_then_retry_succeeds():
    echoed = json.dumps({"id": ID, "tool": "get_metric", "result": REVENUE.result})
    llm = ScriptedLLM([echoed, GOOD])
    out = write(llm, "Revenue?", [REVENUE])
    assert not out.failed and out.raw == [echoed, GOOD]
    assert "copy of a query result" in llm.calls[1][1]  # the retry says what was wrong


def test_two_bad_answers_give_the_fixed_fallback():
    bad = claims({"type": "change", "q_id": ID})
    out = write(ScriptedLLM([bad, bad]), "Revenue?", [REVENUE])
    assert out.failed and out.draft == COULDNT_PHRASE and len(out.errors) == 2
    assert extract_numbers(COULDNT_PHRASE) == []


def test_refusal_texts_have_no_numbers_and_pass_the_checker():
    cat = load_catalogue()
    for category in ["out_of_catalogue", "unsafe", "unclear", "parse_error", "tool_error"]:
        text = refusal_text(Refusal(category=category, reason="needs 42 columns"), cat)
        assert extract_numbers(text) == [] and check_draft(text, {}).passed


def test_a_fetched_metric_the_model_left_out_gets_a_default_claim():
    late = rec({"metric": "late_rate", "label": "Late delivery rate", "unit": "ratio",
                "month": "2018-05", "value": 0.078}, qid="bbbbbbbb")
    out = write(ScriptedLLM([claims({"type": "level", "q_id": ID})]), "Revenue and late?",
                [REVENUE, late])
    assert not out.failed
    assert "[q:bbbbbbbb]" in out.draft and f"[q:{ID}]" in out.draft
    assert check_draft(out.draft, {ID: REVENUE, "bbbbbbbb": late}).passed


def test_covered_metrics_get_no_extra_claim():
    out = write(ScriptedLLM([claims({"type": "level", "q_id": ID})]), "Revenue?", [REVENUE])
    assert out.draft.count("[q:") == 1


def test_left_out_metric_with_breakdowns_gets_change_and_its_most_concentrated_breakdown():
    broad = rec({**_bd(False).result, "metric": "late_rate"}, tool="breakdown_change",
                qid="aaaaaaaa")
    sharp = rec({**_bd(True).result, "metric": "late_rate", "concentration_pp": 40.0},
                tool="breakdown_change", qid="cccccccc")
    out = write(ScriptedLLM([claims({"type": "level", "q_id": ID})]), "Revenue and late?",
                [REVENUE, broad, sharp])
    assert "[q:cccccccc]" in out.draft and "[q:aaaaaaaa]" not in out.draft
    assert check_draft(out.draft, {ID: REVENUE, "aaaaaaaa": broad, "cccccccc": sharp}).passed
