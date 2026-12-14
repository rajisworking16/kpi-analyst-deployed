"""Tool tests against the synthetic fixture (design rule B).

Expected values are computed here straight from the RAW fixture tables (orders,
order_items, customers), not from the order_lines view or the catalogue SQL, so a bug
in either shows up as a mismatch.
"""

from __future__ import annotations

import pytest

from app.catalogue import load_catalogue
from app.tools import (
    ToolContext,
    ToolError,
    breakdown_change,
    compare_periods,
    get_metric,
    list_metrics,
)

A, B = "2018-04", "2018-05"


@pytest.fixture()
def ctx(fixture_con) -> ToolContext:
    return ToolContext(fixture_con, load_catalogue())


def _revenue(con, month: str) -> float:
    return con.execute(
        "SELECT SUM(i.price) FROM order_items i JOIN orders o USING (order_id) "
        "WHERE o.order_status = 'delivered' "
        "AND strftime(o.order_purchase_timestamp, '%Y-%m') = ?", [month]).fetchone()[0]


def _late_by_state(con, month: str) -> dict[str, tuple[int, int]]:
    """state -> (late delivered orders, delivered orders with a delivery date)."""
    rows = con.execute(
        "SELECT c.customer_state, "
        "  SUM(CASE WHEN CAST(o.order_delivered_customer_date AS DATE) "
        "           > CAST(o.order_estimated_delivery_date AS DATE) THEN 1 ELSE 0 END), "
        "  COUNT(*) "
        "FROM orders o JOIN customers c USING (customer_id) "
        "WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL "
        "AND strftime(o.order_purchase_timestamp, '%Y-%m') = ? GROUP BY 1", [month]).fetchall()
    return {state: (late, n) for state, late, n in rows}


# --- list_metrics / get_metric ----------------------------------------------------

def test_list_metrics_runs_no_sql(ctx):
    rec = list_metrics(ctx)
    assert rec.sql == []
    assert len(rec.result["metrics"]) == 10


def test_get_metric_revenue_matches_raw_tables(ctx, fixture_con):
    rec = get_metric(ctx, "revenue", B)
    assert rec.result["value"] == pytest.approx(_revenue(fixture_con, B))
    assert len(rec.query_id) == 8 and rec.params == {"months": [B]}


def test_get_metric_cancellation_rate_matches_raw_tables(ctx, fixture_con):
    canceled, placed = fixture_con.execute(
        "SELECT COUNT(*) FILTER (WHERE order_status = 'canceled'), COUNT(*) FROM orders o "
        "WHERE strftime(o.order_purchase_timestamp, '%Y-%m') = ?", [A]).fetchone()
    assert get_metric(ctx, "cancellation_rate", A).result["value"] == pytest.approx(
        canceled / placed, abs=1e-6)


def test_revenue_category_slices_add_up_to_total(ctx):
    total = get_metric(ctx, "revenue", B).result["value"]
    segments = get_metric(ctx, "revenue", B, "category").result["segments"]
    assert sum(s["value"] for s in segments) == pytest.approx(total)


def test_orders_category_slices_overlap(ctx):
    total = get_metric(ctx, "orders", B).result["value"]
    segments = get_metric(ctx, "orders", B, "category").result["segments"]
    assert sum(s["value"] for s in segments) > total  # multi-category orders count twice


def test_payment_mix_shares_sum_to_one(ctx):
    segments = get_metric(ctx, "payment_mix_share", B, "payment_type").result["segments"]
    assert sum(s["value"] for s in segments) == pytest.approx(1.0)


# --- compare_periods --------------------------------------------------------------

def test_compare_periods_computes_change_fields(ctx, fixture_con):
    a, b = _revenue(fixture_con, A), _revenue(fixture_con, B)
    r = compare_periods(ctx, "revenue", A, B).result
    assert r["abs_change"] == pytest.approx(b - a, abs=1e-6)
    assert r["pct_change"] == pytest.approx((b - a) / a * 100, abs=1e-6)


# --- breakdown_change -------------------------------------------------------------

def test_breakdown_late_rate_by_state_matches_hand_computation(ctx, fixture_con):
    """Hand-compute rate/mix/interaction from raw tables; parts add up to the change."""
    seg_a, seg_b = _late_by_state(fixture_con, A), _late_by_state(fixture_con, B)
    late_a, n_a = sum(v[0] for v in seg_a.values()), sum(v[1] for v in seg_a.values())
    late_b, n_b = sum(v[0] for v in seg_b.values()), sum(v[1] for v in seg_b.values())
    big_r0, big_r1 = late_a / n_a, late_b / n_b

    expected = {}
    for state in seg_a.keys() & seg_b.keys():
        r0, w0 = seg_a[state][0] / seg_a[state][1], seg_a[state][1] / n_a
        r1, w1 = seg_b[state][0] / seg_b[state][1], seg_b[state][1] / n_b
        expected[state] = {
            "rate_effect": (r1 - r0) * w0,
            "mix_effect": (w1 - w0) * (r0 - big_r0),
            "interaction_effect": (w1 - w0) * (r1 - r0),
        }
    assert seg_a.keys() == seg_b.keys()  # all 5 states in both months
    assert sum(sum(p.values()) for p in expected.values()) == pytest.approx(big_r1 - big_r0)

    r = breakdown_change(ctx, "late_rate", A, B, "customer_state", top_k=20).result
    assert r["method"] == "ratio" and r["partition"] is True
    assert "overlap_note" not in r
    assert r["overall_change"] == pytest.approx(big_r1 - big_r0, abs=1e-6)
    assert r["contributions_sum"] == pytest.approx(r["overall_change"], abs=1e-6)
    for row in r["segments"]:
        want = expected[row["segment"]]
        for part in ("rate_effect", "mix_effect", "interaction_effect"):
            assert row[part] == pytest.approx(want[part], abs=1e-6)
        assert row["contribution"] == pytest.approx(sum(want.values()), abs=1e-6)


def test_breakdown_ranks_by_absolute_contribution(ctx):
    rows = breakdown_change(ctx, "aov", A, B, "customer_state", top_k=20).result["segments"]
    sizes = [abs(row["contribution"]) for row in rows]
    assert sizes == sorted(sizes, reverse=True)


def test_breakdown_revenue_by_category_partitions(ctx):
    r = breakdown_change(ctx, "revenue", A, B, "category", top_k=3).result
    assert r["partition"] is True and "overlap_note" not in r
    assert len(r["segments"]) == 3
    top = sum(row["contribution"] for row in r["segments"])
    assert top + r["other_segments_contribution"] == pytest.approx(r["overall_change"])
    assert sum(row["share_of_change_pct"] for row in r["segments"]) == pytest.approx(
        top / r["overall_change"] * 100, abs=1e-4)


@pytest.mark.parametrize("metric", ["orders", "aov", "late_rate"])
def test_breakdown_order_metric_by_category_returns_overlap_note(ctx, metric):
    r = breakdown_change(ctx, metric, A, B, "category").result
    assert r["partition"] is False
    assert "overlap_note" in r
    assert isinstance(r["concentrated"], bool)  # still judged, with approximate shares


def test_breakdown_freight_ratio_by_category_partitions(ctx):
    r = breakdown_change(ctx, "freight_ratio", A, B, "category", top_k=20).result
    assert r["partition"] is True
    assert r["contributions_sum"] == pytest.approx(r["overall_change"], abs=1e-6)


def test_breakdown_payment_mix_share_changes_sum_to_zero(ctx):
    r = breakdown_change(ctx, "payment_mix_share", A, B, "payment_type", top_k=20).result
    assert r["method"] == "share"
    assert r["contributions_sum"] == pytest.approx(0.0, abs=1e-6)


def test_every_breakdown_carries_no_cause_caveat(ctx):
    assert "not causes" in breakdown_change(ctx, "revenue", A, B, "customer_state").result[
        "caveat"]


# --- validation -------------------------------------------------------------------

@pytest.mark.parametrize("call", [
    lambda c: get_metric(c, "profit", B),
    lambda c: get_metric(c, "revenue", "May 2018"),
    lambda c: get_metric(c, "revenue", B, "product_id"),
    lambda c: get_metric(c, "revenue", B, "category; DROP TABLE orders"),
    lambda c: get_metric(c, "late_rate", B, "payment_type"),
    lambda c: get_metric(c, "payment_mix_share", B),
    lambda c: get_metric(c, "revenue", "2019-01"),
    lambda c: compare_periods(c, "revenue", B, B),
    lambda c: breakdown_change(c, "revenue", A, B, "category", top_k=0),
    lambda c: breakdown_change(c, "revenue", A, B, None),
])
def test_bad_arguments_raise_tool_error(ctx, call):
    with pytest.raises(ToolError):
        call(ctx)


def test_query_id_is_deterministic(ctx):
    assert get_metric(ctx, "orders", A).query_id == get_metric(ctx, "orders", A).query_id
    assert get_metric(ctx, "orders", A).query_id != get_metric(ctx, "orders", B).query_id
