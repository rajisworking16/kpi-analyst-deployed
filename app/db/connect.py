"""Open DuckDB connections and create the schema.

Why this module exists: the raw table DDL and the `order_lines` view live in .sql
files next to it, and three callers need them (the real-data loader, the CI fixture
builder, and the app). Keeping one entry point means all three build the exact same
schema (design rule B).

The app only ever opens the database read-only. Writes happen in scripts/load_data.py
and tests/fixtures/make_fixture.py, never at request time.
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

DB_DIR = Path(__file__).parent
RAW_SCHEMA_SQL = DB_DIR / "raw_schema.sql"
VIEWS_SQL = DB_DIR / "views.sql"

# Raw tables in the order they are created and loaded, mapped to their Kaggle CSV name.
RAW_TABLE_FILES: dict[str, str] = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


def default_db_path() -> Path:
    """Path from DUCKDB_PATH in the environment, else data/olist.duckdb."""
    return Path(os.getenv("DUCKDB_PATH", "data/olist.duckdb"))


def create_raw_tables(con: duckdb.DuckDBPyConnection) -> None:
    """Create the empty raw tables (fails if they already exist)."""
    con.execute(RAW_SCHEMA_SQL.read_text())


def create_views(con: duckdb.DuckDBPyConnection) -> None:
    """Create or replace the `order_lines` view over the raw tables."""
    con.execute(VIEWS_SQL.read_text())


def connect_read_only(path: Path | str | None = None) -> duckdb.DuckDBPyConnection:
    """Open the database read-only. Raises if the file does not exist."""
    path = Path(path) if path else default_db_path()
    if not path.exists():
        raise FileNotFoundError(f"No database at {path}. Run `make data` (or the fixture).")
    return duckdb.connect(str(path), read_only=True)
