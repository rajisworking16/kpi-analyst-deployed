"""Load the Olist CSVs from data/raw/ into data/olist.duckdb.

Run with `make data`. Tables are created from app/db/raw_schema.sql (the same DDL the
CI fixture uses), then each CSV is inserted by column name. The database is built in a
temporary file and moved into place at the end, so a failed load never leaves a
half-built database behind.

The real data never leaves this machine and is never committed (hard rule 8).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

from app.db.connect import RAW_TABLE_FILES, create_raw_tables, create_views, default_db_path

DEFAULT_RAW_DIR = Path("data/raw")


def missing_csvs(raw_dir: Path) -> list[str]:
    """Names of expected CSVs that are not in raw_dir."""
    return [name for name in RAW_TABLE_FILES.values() if not (raw_dir / name).exists()]


def build_database(raw_dir: Path, db_path: Path) -> Path:
    """Create db_path from the CSVs in raw_dir. Replaces any existing file."""
    missing = missing_csvs(raw_dir)
    if missing:
        raise FileNotFoundError(
            f"Missing CSVs in {raw_dir}: {', '.join(missing)}. See scripts/get_data.md."
        )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".building.duckdb")
    tmp_path.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp_path))
    try:
        create_raw_tables(con)
        for table, filename in RAW_TABLE_FILES.items():
            # Table names come from the fixed RAW_TABLE_FILES dict, never from input.
            # all_varchar keeps zip codes' leading zeros; INSERT casts to the DDL types.
            con.execute(
                f"INSERT INTO {table} BY NAME "  # noqa: S608
                "SELECT * FROM read_csv(?, header = true, all_varchar = true)",
                [str(raw_dir / filename)],
            )
        create_views(con)
    finally:
        con.close()
    tmp_path.replace(db_path)
    return db_path


def table_counts(db_path: Path) -> dict[str, int]:
    """Row count per raw table plus the order_lines view."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        names = [*RAW_TABLE_FILES, "order_lines"]
        counts = {n: con.execute(f"SELECT COUNT(*) FROM {n}").fetchone() for n in names}  # noqa: S608
        return {n: row[0] if row else 0 for n, row in counts.items()}
    finally:
        con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--db", type=Path, default=None)
    args = parser.parse_args()
    db_path = build_database(args.raw, args.db or default_db_path())
    for name, count in table_counts(db_path).items():
        print(f"{name:22s} {count:>9,d}")
    print(f"Wrote {db_path}")


if __name__ == "__main__":
    main()
