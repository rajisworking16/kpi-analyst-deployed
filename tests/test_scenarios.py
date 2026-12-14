"""Scenario injection on copies of the fixture DB. Each op must move its target
segment in the eval month, and leave other months alone."""

from __future__ import annotations

import duckdb
import pytest

from app.catalogue import load_catalogue
from app.tools import ToolContext, breakdown_change, get_metric
from evals.scenarios.inject import inject
from evals.sets import load_holdout, load_tuning

MONTH, PREV = "2018-05", "2018-04"


def _ctx(path) -> ToolContext:
    return ToolContext(duckdb.connect(str(path), read_only=True), load_catalogue())


def _value(path, metric, month=MONTH, dimension=None, segment=None):
    rec = get_metric(_ctx(path), metric, month, dimension)
    if dimension is None:
        return rec.result["value"]
    return {s["segment"]: s["value"] for s in rec.result["segments"]}.get(segment)


def run(tmp_path, base, *ops):
    out = tmp_path / "s.duckdb"
    affected = inject({"ops": list(ops)}, base, out)
    assert all(a > 0 for a in affected), affected
    return out


def test_delete_orders_removes_segment_orders(tmp_path, fixture_db_path):
    op = {"op": "delete_orders", "dimension": "category", "segment": "health_beauty",
          "fraction": [1.0, 1.0]}
    out = run(tmp_path, fixture_db_path, op)
    assert _value(out, "revenue", dimension="category", segment="health_beauty") is None
    assert _value(out, "revenue", PREV) == _value(fixture_db_path, "revenue", PREV)


def test_delay_raises_late_rate_for_state(tmp_path, fixture_db_path):
    out = run(tmp_path, fixture_db_path, {"op": "delay", "state": "MG", "days": [20, 30]})
    before = _value(fixture_db_path, "late_rate", dimension="customer_state", segment="MG")
    after = _value(out, "late_rate", dimension="customer_state", segment="MG")
    assert after > before


def test_cancel_orders_raises_cancellation_rate(tmp_path, fixture_db_path):
    op = {"op": "cancel_orders", "dimension": "customer_state", "segment": "SP",
          "fraction": [0.5, 0.5]}
    out = run(tmp_path, fixture_db_path, op)
    assert _value(out, "cancellation_rate") > _value(fixture_db_path, "cancellation_rate")


def test_duplicate_orders_adds_orders(tmp_path, fixture_db_path):
    out = run(tmp_path, fixture_db_path,
              {"op": "duplicate_orders", "state": "SP", "fraction": [0.5, 0.5]})
    assert _value(out, "orders") > _value(fixture_db_path, "orders")


def test_switch_payment_moves_share(tmp_path, fixture_db_path):
    op = {"op": "switch_payment", "from": "credit_card", "to": "voucher", "fraction": [0.9, 0.9]}
    out = run(tmp_path, fixture_db_path, op)
    before = _value(fixture_db_path, "payment_mix_share", dimension="payment_type",
                    segment="voucher")
    assert _value(out, "payment_mix_share", dimension="payment_type",
                  segment="voucher") > before


def test_scale_freight_by_category_only_touches_that_category(tmp_path, fixture_db_path):
    op = {"op": "scale_freight", "dimension": "category", "segment": "health_beauty",
          "factor": [3.0, 3.0]}
    out = run(tmp_path, fixture_db_path, op)
    for cat, grew in [("health_beauty", True), ("housewares", False)]:
        before = _value(fixture_db_path, "freight_ratio", dimension="category", segment=cat)
        after = _value(out, "freight_ratio", dimension="category", segment=cat)
        assert (after > before) if grew else after == pytest.approx(before)


def test_lower_reviews_lowers_segment_score(tmp_path, fixture_db_path):
    op = {"op": "lower_reviews", "dimension": "category", "segment": "bed_bath_table",
          "fraction": [0.9, 0.9]}
    out = run(tmp_path, fixture_db_path, op)
    seg = {"dimension": "category", "segment": "bed_bath_table"}
    assert _value(out, "avg_review_score", **seg) < _value(fixture_db_path,
                                                           "avg_review_score", **seg)


def test_injection_is_deterministic(tmp_path, fixture_db_path):
    op = {"op": "delete_random", "fraction": [0.2, 0.2]}
    a = inject({"ops": [op]}, fixture_db_path, tmp_path / "a.duckdb")
    b = inject({"ops": [op]}, fixture_db_path, tmp_path / "b.duckdb")
    assert a == b
    assert _value(tmp_path / "a.duckdb", "revenue") == _value(tmp_path / "b.duckdb", "revenue")


def test_unknown_dimension_is_rejected(tmp_path, fixture_db_path):
    with pytest.raises(ValueError):
        inject({"ops": [{"op": "delete_orders", "dimension": "order_id; DROP TABLE x",
                         "segment": "a", "fraction": [1, 1]}]},
               fixture_db_path, tmp_path / "x.duckdb")


@pytest.mark.parametrize("q", [q for q in load_tuning() + load_holdout() if q.scenario],
                         ids=lambda q: q.id)
def test_every_scenario_runs_on_the_fixture(tmp_path, fixture_db_path, q):
    """Every eval scenario injects without error (the v1 seller id is absent from the
    fixture, so that one op affects 0 rows here; on real data it is the top seller)."""
    out = tmp_path / f"{q.id}.duckdb"
    inject(q.scenario.model_dump(), fixture_db_path, out)
    metric = q.metrics[0]
    dims = load_catalogue().metrics[metric].dimensions
    rec = breakdown_change(_ctx(out), metric, PREV, MONTH, dims[0])
    assert rec.result["segments"]
