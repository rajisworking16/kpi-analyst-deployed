"""Tests for the synthetic CI fixture (design rule B)."""

from __future__ import annotations

import hashlib

import duckdb

from app.db.connect import RAW_TABLE_FILES
from tests.fixtures.make_fixture import MONTHS, build_fixture


def _digest(path) -> str:
    """Hash of every raw table's sorted contents, to compare two builds."""
    con = duckdb.connect(str(path), read_only=True)
    h = hashlib.sha256()
    for table in RAW_TABLE_FILES:
        rows = con.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()  # noqa: S608
        h.update(repr(rows).encode())
    con.close()
    return h.hexdigest()


def test_fixture_is_deterministic(tmp_path):
    a = build_fixture(tmp_path / "a.duckdb")
    b = build_fixture(tmp_path / "b.duckdb")
    assert _digest(a) == _digest(b)


def test_fixture_is_small(fixture_con):
    n_orders = fixture_con.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert 300 <= n_orders <= 500


def test_fixture_covers_expected_months(fixture_con):
    months = [r[0] for r in fixture_con.execute(
        "SELECT DISTINCT order_month FROM order_lines ORDER BY 1").fetchall()]
    assert months == MONTHS


def test_order_lines_keeps_orders_without_items(fixture_con):
    no_items = fixture_con.execute(
        "SELECT COUNT(*) FROM order_lines WHERE order_item_id IS NULL").fetchone()[0]
    expected = fixture_con.execute(
        "SELECT COUNT(*) FROM orders o WHERE NOT EXISTS "
        "(SELECT 1 FROM order_items i WHERE i.order_id = o.order_id)").fetchone()[0]
    assert no_items == expected > 0


def test_order_lines_has_one_row_per_item(fixture_con):
    with_items = fixture_con.execute(
        "SELECT COUNT(*) FROM order_lines WHERE order_item_id IS NOT NULL").fetchone()[0]
    assert with_items == fixture_con.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]


def test_review_score_is_mean_of_order_reviews(fixture_con):
    order_id, expected = fixture_con.execute(
        "SELECT order_id, AVG(review_score) FROM reviews GROUP BY order_id "
        "HAVING COUNT(*) > 1").fetchone()
    got = fixture_con.execute(
        "SELECT DISTINCT review_score FROM order_lines WHERE order_id = ?", [order_id]
    ).fetchall()
    assert got == [(expected,)]


def test_unknown_category_for_untranslated_product(fixture_con):
    cats = {r[0] for r in fixture_con.execute(
        "SELECT DISTINCT category FROM order_lines WHERE category IS NOT NULL").fetchall()}
    assert "unknown" in cats and "health_beauty" in cats


def test_payment_type_is_largest_payment(fixture_con):
    order_id = fixture_con.execute(
        "SELECT order_id FROM payments GROUP BY order_id "
        "HAVING COUNT(DISTINCT payment_type) > 1 LIMIT 1").fetchone()[0]
    largest = fixture_con.execute(
        "SELECT payment_type FROM payments WHERE order_id = ? "
        "ORDER BY payment_value DESC LIMIT 1", [order_id]).fetchone()[0]
    got = fixture_con.execute(
        "SELECT DISTINCT payment_type FROM order_lines WHERE order_id = ?", [order_id]
    ).fetchall()
    assert got == [(largest,)]
