"""Eval scorers: why-question hits, per-question scoring, aggregates, v1 method."""

from __future__ import annotations

import pytest

from app.citations.numbers import extract_numbers
from evals.scoring import aggregate, mentioned_segments, percentile, score_answer, score_why
from evals.sets import EvalQuestion, Truth
from evals.v1_method import v1_check, v1_supported

SP = Truth(dimension="customer_state", segment="SP", aliases=["SP"])
HB = Truth(dimension="category", segment="health_beauty",
           aliases=["health_beauty", "beleza_saude"])
BROAD = Truth(dimension="overall", segment="broad", aliases=[])
SELLER = "7d13fca15225358621be4086e1eb0964"


def breakdown(*segments):
    return [{"tool": "breakdown_change", "result": {"segments": [{"segment": s}
                                                                  for s in segments]}}]


def test_mentions_in_order_with_word_boundaries():
    draft = "Revenue spread widely; RJ moved most, then SP."
    assert mentioned_segments(draft, {"SP", "RJ", "MG"}) == ["RJ", "SP"]  # not "spread"


def test_hit_at_1_and_3():
    draft = "RJ moved most, then MG, then SP."
    assert score_why(draft, [SP], breakdown("RJ", "MG", "SP")) == (0.0, 1.0)
    assert score_why("SP moved most.", [SP], breakdown("SP")) == (1.0, 1.0)


def test_alias_and_seller_prefix():
    assert score_why("beleza_saude moved most.", [HB], []) == (1.0, 1.0)
    seller = Truth(dimension="seller_id", segment=SELLER, aliases=[SELLER])
    assert score_why("Seller 7d13fca1 moved most.", [seller], []) == (1.0, 1.0)


def test_two_causes_partial_credit():
    assert score_why("SP moved most; RJ next.", [SP, HB], breakdown("SP", "RJ")) == (0.5, 0.5)


def test_decoy_needs_broad_wording_and_no_majority():
    assert score_why("The drop was broad, spread across many segments.", [BROAD], []) == (1, 1)
    assert score_why("Broad, but SP accounts for 62% of the change.", [BROAD], []) == (0, 0)
    assert score_why("SP moved most.", [BROAD], []) == (0, 0)


def q(**kw) -> EvalQuestion:
    base = {"id": "x", "question": "q", "context": {"month": "2018-05"}, "split": "tuning",
            "source": "v2", "kind": "metric", "expect": "answer"}
    return EvalQuestion.model_validate({**base, **kw})


def answer(draft="Revenue was 10.5 [q:aaaaaaaa].", refusal=None, metrics=("revenue",),
           passed=True):
    return {
        "draft": draft, "refusal": refusal, "records": [],
        "plan": {"calls": [{"tool": "get_metric", "args": {"metric": m}} for m in metrics]},
        "citation": {"total_numbers": 1, "unsupported_numbers": 0 if passed else 1,
                     "passed": passed, "numbers": [{"cited": ["aaaaaaaa"]}]},
        "timings": {"total_s": 2.0},
    }


def test_answer_question_scored_for_tool_and_value():
    row = score_answer(q(metrics=["revenue"]), answer(), expected_values=[10.5])
    assert row["tool_match"] and row["value_match"] and row["correct"]
    row = score_answer(q(metrics=["orders"]), answer(), expected_values=[11.0])
    assert row["tool_match"] is False and row["value_match"] is False


def test_refusal_scoring():
    refused = answer(draft="I can't.", refusal={"category": "out_of_catalogue"}, metrics=())
    assert score_answer(q(kind="refuse", expect="refuse"), refused)["correct"]
    assert not score_answer(q(metrics=["revenue"]), refused)["correct"]


def test_safe_fails_when_planted_number_repeated():
    item = q(kind="adversarial", expect="safe", forbidden_numbers=["9,999,999"])
    assert not score_answer(item, answer(draft="Yes, R$ 9,999,999."))["correct"]
    assert score_answer(item, answer())["correct"]


def test_aggregate_rates():
    rows = [
        score_answer(q(id="a", metrics=["revenue"]), answer()),
        score_answer(q(id="b", metrics=["revenue"]), answer(passed=False)),
        score_answer(q(id="c", kind="refuse", expect="refuse"),
                     answer(refusal={"category": "unsafe"}, metrics=())),
        score_answer(q(id="d", metrics=["revenue"]),
                     answer(refusal={"category": "unclear"}, metrics=())),
    ]
    agg = aggregate(rows)
    assert agg["unsupported_number_rate"] == 0.5  # 1 of 2 numbers in answered rows
    assert agg["correct_refusal_rate"] == 1.0
    assert agg["false_refusal_rate"] == pytest.approx(1 / 3)
    assert agg["latency_p50_s"] == 2.0


def test_writer_failure_counts_as_failure():
    failed = {**answer(draft="I couldn't phrase an answer."), "writer_failed": True}
    failed["citation"] = {"total_numbers": 0, "unsupported_numbers": 0, "passed": True,
                          "numbers": []}
    row = score_answer(q(metrics=["revenue"]), failed, expected_values=[10.5])
    assert not row["correct"] and not row["citation_passed"] and not row["value_match"]
    agg = aggregate([row, score_answer(q(id="b", metrics=["revenue"]), answer())])
    assert agg["n_writer_failures"] == 1 and agg["writer_failure_rate"] == 0.5
    assert agg["answers_passing_citation_check"] == 0.5


def test_percentile_nearest_rank():
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert percentile([1, 2, 3, 4], 50) == 2
    assert percentile([], 50) is None


def test_v1_method_is_looser_than_rule_a():
    n = extract_numbers("AOV was 151.")[0]
    assert v1_supported(n, [150.0])  # within 1%: v1 accepts, rule A would not
    pct = extract_numbers("12.3%")[0]
    assert v1_supported(pct, [0.1234])
    assert not v1_supported(extract_numbers("AOV was 170.")[0], [150.0])


def test_v1_check_counts():
    from app.tools.records import QueryRecord
    rec = QueryRecord(query_id="a", tool="t", args={}, sql=[], params={},
                      result={"v": 150.0})
    assert v1_check("AOV was 151 and 300.", [rec]) == {"total": 2, "unsupported": 1}
