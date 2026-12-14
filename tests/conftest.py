"""Shared pytest fixtures.

`fixture_db` builds the synthetic Olist DuckDB once per test session (design rule B).
Every Tier 1 test that needs data uses it; no test ever opens data/olist.duckdb.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from tests.fixtures.make_fixture import build_fixture


@pytest.fixture(scope="session")
def fixture_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_fixture(tmp_path_factory.mktemp("db") / "olist_fixture.duckdb")


@pytest.fixture()
def fixture_con(fixture_db_path: Path):
    con = duckdb.connect(str(fixture_db_path), read_only=True)
    yield con
    con.close()
