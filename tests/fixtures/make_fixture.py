"""Build a tiny synthetic Olist-shaped DuckDB for CI (design rule B).

CI never sees the real Olist data. This script makes a few hundred fake orders with a
fixed random seed, using the exact same table DDL as the real loader
(app/db/raw_schema.sql), so every Tier 1 test runs on known, reproducible data.

Expected values in Tier 1 tests must be computed from THIS fixture, never copied from
the real data.

What the fixture contains (by design, so every metric and dimension has something to
measure):
  * months 2018-01 to 2018-06, about 65 orders a month
  * 5 states, 8 sellers, 5 categories plus one product with no category ('unknown')
  * mostly delivered orders, some canceled (a few with no items), some shipped
  * some late deliveries, some orders with no review, one order with two reviews
  * mixed payment types, including orders paid with two types

Usage: python -m tests.fixtures.make_fixture [path]
"""

from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

from app.db.connect import create_raw_tables, create_views

SEED = 42
MONTHS = ["2018-01", "2018-02", "2018-03", "2018-04", "2018-05", "2018-06"]
ORDERS_PER_MONTH = 65
STATES = ["SP", "RJ", "MG", "RS", "PR"]
CATEGORIES = {  # Portuguese name -> English name
    "beleza_saude": "health_beauty",
    "cama_mesa_banho": "bed_bath_table",
    "utilidades_domesticas": "housewares",
    "esporte_lazer": "sports_leisure",
    "relogios_presentes": "watches_gifts",
}
PAYMENT_TYPES = ["credit_card", "boleto", "voucher", "debit_card"]
DEFAULT_PATH = Path("tests/fixtures/olist_fixture.duckdb")


def _id(prefix: str, n: int) -> str:
    """Readable fake id, e.g. 'order_0007'."""
    return f"{prefix}_{n:04d}"


def _rows(rng: random.Random) -> dict[str, list[tuple]]:
    """Generate all raw table rows. Pure function of the seeded rng."""
    sellers = [(_id("seller", i), f"{10000 + i}", "city", rng.choice(STATES)) for i in range(8)]
    products: list[tuple] = []
    for i in range(20):
        category = list(CATEGORIES)[i % len(CATEGORIES)]
        products.append((_id("product", i), category, 40, 300, 2, 500, 20, 10, 15))
    products.append((_id("product", 20), None, None, None, None, 500, 20, 10, 15))
    translation = [(pt, en) for pt, en in CATEGORIES.items()]

    customers, orders, items, payments, reviews = [], [], [], [], []
    n = 0
    for month in MONTHS:
        start = datetime.strptime(month + "-01", "%Y-%m-%d")
        for _ in range(ORDERS_PER_MONTH):
            order_id, customer_id = _id("order", n), _id("customer", n)
            customers.append(
                (customer_id, _id("person", n % 300), f"{rng.randint(1000, 99999):05d}",
                 "city", rng.choice(STATES))
            )
            bought = start + timedelta(days=rng.randint(0, 27), hours=rng.randint(0, 23))
            estimated = bought + timedelta(days=rng.randint(15, 25))
            roll = rng.random()
            status = "delivered" if roll < 0.88 else ("canceled" if roll < 0.95 else "shipped")
            delivered = None
            if status == "delivered":
                delivered = bought + timedelta(days=rng.randint(3, 28), hours=rng.randint(0, 23))
            orders.append((order_id, customer_id, status, bought, bought, None, delivered,
                           estimated))

            n_items = 0 if (status == "canceled" and rng.random() < 0.4) else rng.randint(1, 3)
            total = 0.0
            for k in range(1, n_items + 1):
                price = round(rng.uniform(15, 400), 2)
                freight = round(rng.uniform(5, 40), 2)
                total += price + freight
                items.append((order_id, k, rng.choice(products)[0], rng.choice(sellers)[0],
                              bought + timedelta(days=3), price, freight))

            if total > 0 and rng.random() < 0.15:  # split across two payment types
                first, second = rng.sample(PAYMENT_TYPES, 2)
                payments.append((order_id, 1, first, 1, round(total * 0.7, 2)))
                payments.append((order_id, 2, second, 1, round(total * 0.3, 2)))
            elif total > 0:
                payments.append((order_id, 1, rng.choice(PAYMENT_TYPES), rng.randint(1, 6),
                                 round(total, 2)))

            if rng.random() < 0.9:
                reviews.append((_id("review", n), order_id, rng.randint(1, 5), None, None,
                                bought + timedelta(days=30), bought + timedelta(days=31)))
            n += 1

    # One order with two reviews, to exercise the "mean of the order's reviews" rule.
    reviews.append((_id("review", 9999), reviews[0][1], 1, None, None,
                    reviews[0][5], reviews[0][6]))
    return {
        "orders": orders, "order_items": items, "payments": payments, "reviews": reviews,
        "customers": customers, "sellers": sellers, "products": products,
        "category_translation": translation,
    }


def build_fixture(path: Path = DEFAULT_PATH, seed: int = SEED) -> Path:
    """Write the fixture database to `path` (replacing it) and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = duckdb.connect(str(path))
    try:
        create_raw_tables(con)
        for table, rows in _rows(random.Random(seed)).items():
            placeholders = ", ".join("?" * len(rows[0]))
            # Table names come from _rows' fixed keys, never from input.
            con.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)  # noqa: S608
        create_views(con)
    finally:
        con.close()
    return path


if __name__ == "__main__":
    print(build_fixture(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH))
