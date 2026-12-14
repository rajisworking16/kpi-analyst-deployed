"""Plant a known change in one month of a copy of the database, for "why" questions.

Ported from v1 (ai-kpi-analyst, eval/inject.py, by the same author): the same
operations, the same seed (42) and the same month (2018-05), so v1's 12 scenarios mean
the same thing here. Rewritten for this repo's `order_lines` view and to keep SQL text
fixed: segment values and amounts are bound parameters, and the dimension column comes
from a fixed map, never from text.

Differences from v1, on purpose:
  * v1 retried at a stronger level if its anomaly detector did not flag the target
    KPI. v2 has no detector, so every scenario uses its base level (level 0). The
    [base, stronger] lists are kept so the scenario files stay comparable.
  * Ops that took only `state` in v1 also accept `dimension` + `segment`, and there is
    one new op, `lower_reviews`, for the new holdout scenarios.

Used by evals/runner.py, which plants each "why" question's scenario in a temporary
copy of the database before asking the question.
"""

from __future__ import annotations

import random
import shutil
from pathlib import Path

import duckdb

SEED = 42
EVAL_MONTH = "2018-05"
CHILD_TABLES_DELETE = [
    "DELETE FROM order_items WHERE order_id IN (SELECT order_id FROM _sel)",
    "DELETE FROM payments WHERE order_id IN (SELECT order_id FROM _sel)",
    "DELETE FROM reviews WHERE order_id IN (SELECT order_id FROM _sel)",
    "DELETE FROM orders WHERE order_id IN (SELECT order_id FROM _sel)",
]
# Orders in one segment of one month. Fixed SQL per dimension; values are bound.
SEGMENT_ORDERS_SQL = {
    "category": "SELECT DISTINCT order_id FROM order_lines "
                "WHERE order_month = ? AND category = ?",
    "customer_state": "SELECT DISTINCT order_id FROM order_lines "
                      "WHERE order_month = ? AND customer_state = ?",
    "seller_id": "SELECT DISTINCT order_id FROM order_lines "
                 "WHERE order_month = ? AND seller_id = ?",
    "payment_type": "SELECT DISTINCT order_id FROM order_lines "
                    "WHERE order_month = ? AND payment_type = ?",
}
DELIVERED_ONLY = " AND delivery_days IS NOT NULL"
# Items of the selected orders whose product is in one category (English name, as in
# the order_lines view). Written out in full; values are bound.
SCALE_PRICE_IN_CATEGORY = (
    "UPDATE order_items SET price = price * ? "
    "WHERE order_id IN (SELECT order_id FROM _sel) AND product_id IN ("
    "SELECT p.product_id FROM products p LEFT JOIN category_translation t "
    "USING (product_category_name) WHERE COALESCE(t.product_category_name_english, "
    "p.product_category_name, 'unknown') = ?)"
)
SCALE_FREIGHT_IN_CATEGORY = (
    "UPDATE order_items SET freight_value = freight_value * ? "
    "WHERE order_id IN (SELECT order_id FROM _sel) AND product_id IN ("
    "SELECT p.product_id FROM products p LEFT JOIN category_translation t "
    "USING (product_category_name) WHERE COALESCE(t.product_category_name_english, "
    "p.product_category_name, 'unknown') = ?)"
)


# --- helpers ------------------------------------------------------------------------

def _ids(con, sql: str, params: list) -> list[str]:
    return sorted(r[0] for r in con.execute(sql, params).fetchall())


def _sample(ids: list[str], fraction: float, rng: random.Random) -> list[str]:
    k = round(len(ids) * fraction)
    return sorted(rng.sample(ids, k)) if k < len(ids) else list(ids)


def _select(con, ids: list[str]) -> None:
    """Put `ids` in the temp table _sel that the UPDATE/DELETE statements read."""
    con.execute("CREATE OR REPLACE TEMP TABLE _sel (order_id VARCHAR)")
    if ids:
        con.executemany("INSERT INTO _sel VALUES (?)", [[i] for i in ids])


def _target(op: dict) -> tuple[str, str]:
    """(dimension, segment) of an op; v1's `state` means customer_state."""
    if "state" in op:
        return "customer_state", op["state"]
    if op.get("dimension") not in SEGMENT_ORDERS_SQL:
        raise ValueError(f"op needs state or a dimension in {sorted(SEGMENT_ORDERS_SQL)}")
    return op["dimension"], op["segment"]


def segment_orders(con, month: str, op: dict, delivered_only: bool = False) -> list[str]:
    dimension, segment = _target(op)
    sql = SEGMENT_ORDERS_SQL[dimension] + (DELIVERED_ONLY if delivered_only else "")
    return _ids(con, sql, [month, segment])


def delete_orders(con, ids: list[str]) -> int:
    """Delete orders and their items, payments and reviews."""
    _select(con, ids)
    for sql in CHILD_TABLES_DELETE:
        con.execute(sql)
    return len(ids)


# --- operations (same names and meaning as v1) --------------------------------------

def op_delete_orders(con, month, rng, op, level) -> int:
    return delete_orders(con, _sample(segment_orders(con, month, op), op["fraction"][level],
                                      rng))


def op_delete_random(con, month, rng, op, level) -> int:
    ids = _ids(con, "SELECT order_id FROM orders WHERE "
                    "strftime(order_purchase_timestamp, '%Y-%m') = ?", [month])
    return delete_orders(con, _sample(ids, op["fraction"][level], rng))


def op_scale_price(con, month, rng, op, level) -> int:
    _select(con, segment_orders(con, month, op))
    con.execute(SCALE_PRICE_IN_CATEGORY, [op["factor"][level], op["segment"]])
    return con.execute("SELECT COUNT(*) FROM _sel").fetchone()[0]


def op_delay(con, month, rng, op, level) -> int:
    ids = segment_orders(con, month, op, delivered_only=True)
    _select(con, ids)
    con.execute("UPDATE orders SET order_delivered_customer_date = "
                "order_delivered_customer_date + to_days(CAST(? AS INTEGER)) "
                "WHERE order_id IN (SELECT order_id FROM _sel)", [op["days"][level]])
    if "review_fraction" in op:
        reviewed = _ids(con, "SELECT DISTINCT order_id FROM reviews WHERE order_id IN "
                             "(SELECT order_id FROM _sel)", [])
        _select(con, _sample(reviewed, op["review_fraction"][level], rng))
        con.execute("UPDATE reviews SET review_score = 1 WHERE order_id IN "
                    "(SELECT order_id FROM _sel)")
    return len(ids)


def op_lower_reviews(con, month, rng, op, level) -> int:
    """New in v2: set a fraction of a segment's reviewed orders to score 1."""
    _select(con, segment_orders(con, month, op))
    reviewed = _ids(con, "SELECT DISTINCT order_id FROM reviews WHERE order_id IN "
                         "(SELECT order_id FROM _sel)", [])
    chosen = _sample(reviewed, op["fraction"][level], rng)
    _select(con, chosen)
    con.execute("UPDATE reviews SET review_score = 1 WHERE order_id IN "
                "(SELECT order_id FROM _sel)")
    return len(chosen)


def op_scale_freight(con, month, rng, op, level) -> int:
    ids = segment_orders(con, month, op)
    _select(con, ids)
    if _target(op)[0] == "category":  # only that category's items
        con.execute(SCALE_FREIGHT_IN_CATEGORY, [op["factor"][level], op["segment"]])
    else:
        con.execute("UPDATE order_items SET freight_value = freight_value * ? WHERE order_id "
                    "IN (SELECT order_id FROM _sel)", [op["factor"][level]])
    return len(ids)


def op_duplicate_orders(con, month, rng, op, level) -> int:
    """Copy orders (with items, payments, reviews) under new ids."""
    ids = _sample(segment_orders(con, month, op), op["fraction"][level], rng)
    _select(con, ids)
    con.execute("INSERT INTO orders SELECT * REPLACE (md5(order_id || '_dup') AS order_id) "
                "FROM orders WHERE order_id IN (SELECT order_id FROM _sel)")
    con.execute("INSERT INTO order_items SELECT * REPLACE (md5(order_id || '_dup') AS "
                "order_id) FROM order_items WHERE order_id IN (SELECT order_id FROM _sel)")
    con.execute("INSERT INTO payments SELECT * REPLACE (md5(order_id || '_dup') AS order_id) "
                "FROM payments WHERE order_id IN (SELECT order_id FROM _sel)")
    con.execute("INSERT INTO reviews SELECT * REPLACE (md5(order_id || '_dup') AS order_id, "
                "md5(review_id || '_dup') AS review_id) FROM reviews "
                "WHERE order_id IN (SELECT order_id FROM _sel)")
    return len(ids)


def op_switch_payment(con, month, rng, op, level) -> int:
    rows = con.execute(
        "SELECT p.order_id, p.payment_sequential FROM payments p JOIN orders o "
        "USING (order_id) WHERE strftime(o.order_purchase_timestamp, '%Y-%m') = ? "
        "AND p.payment_type = ? ORDER BY 1, 2", [month, op["from"]]).fetchall()
    chosen = sorted(rng.sample(rows, round(len(rows) * op["fraction"][level])))
    con.execute("CREATE OR REPLACE TEMP TABLE _psel (order_id VARCHAR, seq BIGINT)")
    if chosen:
        con.executemany("INSERT INTO _psel VALUES (?, ?)", [list(r) for r in chosen])
    con.execute("UPDATE payments SET payment_type = ? WHERE (order_id, payment_sequential) "
                "IN (SELECT (order_id, seq) FROM _psel)", [op["to"]])
    return len(chosen)


def op_cancel_orders(con, month, rng, op, level) -> int:
    chosen = _sample(segment_orders(con, month, op), op["fraction"][level], rng)
    _select(con, chosen)
    con.execute("UPDATE orders SET order_status = 'canceled', "
                "order_delivered_customer_date = NULL "
                "WHERE order_id IN (SELECT order_id FROM _sel)")
    return len(chosen)


OPS = {
    "delete_orders": op_delete_orders, "delete_random": op_delete_random,
    "scale_price": op_scale_price, "delay": op_delay, "lower_reviews": op_lower_reviews,
    "scale_freight": op_scale_freight, "duplicate_orders": op_duplicate_orders,
    "switch_payment": op_switch_payment, "cancel_orders": op_cancel_orders,
}


def inject(scenario: dict, base_db: Path, out_path: Path, month: str = EVAL_MONTH,
           level: int = 0) -> list[int]:
    """Copy `base_db` to `out_path` and apply the scenario's ops. Returns rows affected."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(base_db, out_path)
    rng = random.Random(SEED)
    con = duckdb.connect(str(out_path))
    try:
        affected = [OPS[op["op"]](con, month, rng, op, level) for op in scenario["ops"]]
        con.execute("CHECKPOINT")
    finally:
        con.close()
    return affected

