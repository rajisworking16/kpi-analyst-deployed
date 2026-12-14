"""Concentrated or broad (app/tools/concentration.py, cutoff in catalogue/metrics.yaml).

Hand-computed cases first, then breakdown_change on the fixture: a planted segment
must lead and be concentrated; a random, size-proportional deletion must be broad.
The cutoff used here is the catalogue's; these tests never change it.
"""

from __future__ import annotations

import pytest

from app.catalogue import load_catalogue
from app.db.connect import connect_read_only
from app.tools import ToolContext, breakdown_change
from app.tools.concentration import lead_segment, segment_shares
from app.tools.decompose import Contribution
from evals.scenarios.inject import inject

A, B = "2018-04", "2018-05"


def test_cutoff_is_read_from_the_catalogue():
    assert load_catalogue().breakdown.concentration_cutoff_pp == 25


def test_additive_shares_by_hand():
    # Overall 100 -> 80 (change -20). Big: 80 -> 66 (-14). Small: 20 -> 14 (-6).
    cs = [Contribution("big", 80, 66, -14), Contribution("small", 20, 14, -6)]
    shares = segment_shares(cs, "additive", overall_value_a=100, overall_change=-20)
    assert shares["big"].share_of_change_pct == pytest.approx(70)
    assert shares["big"].share_of_base_pct == pytest.approx(80)
    assert shares["big"].excess_share_pp == pytest.approx(-10)
    assert shares["small"].excess_share_pp == pytest.approx(30 - 20)
    assert lead_segment(shares) == "small"  # moved more than its size, though smaller


def test_big_segment_with_proportional_change_is_not_a_lead_by_size():
    # Every segment fell 20%: change shares equal base shares, so no excess anywhere.
    cs = [Contribution("cc", 78, 62.4, -15.6), Contribution("boleto", 22, 17.6, -4.4)]
    shares = segment_shares(cs, "additive", overall_value_a=100, overall_change=-20)
    assert all(s.excess_share_pp == pytest.approx(0) for s in shares.values())


def test_ratio_uses_weight_as_base():
    cs = [Contribution("x", 0.1, 0.3, 0.05, weight_a=0.25)]
    shares = segment_shares(cs, "ratio", overall_value_a=None, overall_change=0.1)
    assert shares["x"].share_of_change_pct == pytest.approx(50)
    assert shares["x"].share_of_base_pct == pytest.approx(25)


def test_share_metric_uses_absolute_contributions():
    # voucher 3% -> 49% (+46), credit card 77% -> 31% (-46): each holds half the moves.
    cs = [Contribution("voucher", 0.03, 0.49, 0.46), Contribution("cc", 0.77, 0.31, -0.46),
          Contribution("boleto", 0.20, 0.20, 0.0)]
    shares = segment_shares(cs, "share", overall_value_a=None, overall_change=0.0)
    assert shares["voucher"].excess_share_pp == pytest.approx(50 - 3)
    assert lead_segment(shares) == "voucher"


def test_no_change_means_no_lead():
    cs = [Contribution("x", 1, 1, 0.0)]
    assert lead_segment(segment_shares(cs, "additive", 1, 0.0)) is None


def _breakdown(db, metric, dimension):
    con = connect_read_only(db)
    try:
        return breakdown_change(ToolContext(con, load_catalogue()), metric, A, B,
                                dimension, top_k=20).result
    finally:
        con.close()


def test_planted_segment_leads_and_is_concentrated(tmp_path, fixture_db_path):
    db = tmp_path / "planted.duckdb"
    inject({"ops": [{"op": "delete_orders", "dimension": "customer_state", "segment": "RJ",
                     "fraction": [0.9, 0.9]}]}, fixture_db_path, db, month=B)
    r = _breakdown(db, "revenue", "customer_state")
    assert r["lead"]["segment"] == "RJ" and r["concentrated"] is True
    assert r["concentration_pp"] == r["lead"]["excess_share_pp"]
    assert r["concentration_pp"] >= r["concentration_cutoff_pp"]


def test_random_size_proportional_drop_is_broad(tmp_path, fixture_db_path):
    """The decoy: orders deleted at random, so every segment shrinks with its size."""
    db = tmp_path / "decoy.duckdb"
    inject({"ops": [{"op": "delete_random", "fraction": [0.2, 0.2]}]}, fixture_db_path, db,
           month=B)
    for dimension in ("customer_state", "payment_type"):
        r = _breakdown(db, "revenue", dimension)
        assert r["concentrated"] is False, (dimension, r["lead"], r["concentration_pp"])


@pytest.mark.parametrize("metric,dimension", [("revenue", "category"),
                                              ("late_rate", "customer_state"),
                                              ("payment_mix_share", "payment_type")])
def test_fields_present_on_fixture(fixture_db_path, metric, dimension):
    r = _breakdown(fixture_db_path, metric, dimension)
    assert isinstance(r["concentrated"], bool) and r["concentration_cutoff_pp"] == 25
    for row in r["segments"]:
        assert {"share_of_base_pct", "excess_share_pp"} <= row.keys()
