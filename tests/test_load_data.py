"""Tests for scripts/load_data.py, run on CSVs exported from the fixture (never real data)."""

from __future__ import annotations

import duckdb
import pytest

from app.db.connect import RAW_TABLE_FILES
from scripts.load_data import build_database, missing_csvs, table_counts


@pytest.fixture()
def raw_dir(tmp_path, fixture_db_path):
    """Write each fixture table to a CSV named like the Kaggle file."""
    out = tmp_path / "raw"
    out.mkdir()
    con = duckdb.connect(str(fixture_db_path), read_only=True)
    for table, filename in RAW_TABLE_FILES.items():
        con.execute(f"COPY {table} TO '{out / filename}' (HEADER)")  # noqa: S608
    con.close()
    return out


def test_round_trip_matches_fixture(raw_dir, tmp_path, fixture_db_path):
    db = build_database(raw_dir, tmp_path / "loaded.duckdb")
    assert table_counts(db) == table_counts(fixture_db_path)


def test_loaded_values_match_fixture(raw_dir, tmp_path, fixture_db_path):
    query = "SELECT order_month, SUM(price), COUNT(DISTINCT order_id) FROM order_lines " \
            "GROUP BY 1 ORDER BY 1"
    db = build_database(raw_dir, tmp_path / "loaded.duckdb")
    with duckdb.connect(str(db), read_only=True) as a, \
            duckdb.connect(str(fixture_db_path), read_only=True) as b:
        got, expected = a.execute(query).fetchall(), b.execute(query).fetchall()
    assert [r[0] for r in got] == [r[0] for r in expected]
    for g, e in zip(got, expected, strict=True):
        assert g[1] == pytest.approx(e[1]) and g[2] == e[2]


def test_missing_csv_is_a_clear_error(raw_dir, tmp_path):
    (raw_dir / "olist_orders_dataset.csv").unlink()
    assert missing_csvs(raw_dir) == ["olist_orders_dataset.csv"]
    with pytest.raises(FileNotFoundError, match="olist_orders_dataset.csv"):
        build_database(raw_dir, tmp_path / "x.duckdb")
    assert not (tmp_path / "x.duckdb").exists()
