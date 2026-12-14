"""Schema and template tests for catalogue/metrics.yaml (Tier 1)."""

from __future__ import annotations

import copy

import pytest
import yaml
from pydantic import ValidationError

from app.catalogue import Catalogue, load_catalogue
from app.catalogue.loader import DEFAULT_CATALOGUE_PATH
from app.tools.query import render_sql
from app.tools.records import ToolContext

V1_METRICS = {
    "revenue", "orders", "aov", "freight_ratio", "avg_delivery_days",
    "late_rate", "avg_review_score", "cancellation_rate",
}


@pytest.fixture()
def raw_yaml() -> dict:
    return yaml.safe_load(DEFAULT_CATALOGUE_PATH.read_text())


def test_catalogue_loads_with_the_approved_ten_metrics():
    cat = load_catalogue()
    assert set(cat.metrics) == V1_METRICS | {"payment_mix_share", "active_customers"}


def test_every_kind_has_a_written_decomposition():
    cat = load_catalogue()
    assert {m.kind for m in cat.metrics.values()} <= set(cat.decompositions)


def test_rejects_dimension_column_outside_allowlist(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["dimensions"]["category"]["column"] = "category; DROP TABLE orders"
    with pytest.raises(ValidationError, match="allowlist"):
        Catalogue.model_validate(bad)


def test_rejects_template_without_months_param(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["metrics"]["revenue"]["sql"] = "SELECT {segment} FROM order_lines"
    with pytest.raises(ValidationError, match="months"):
        Catalogue.model_validate(bad)


def test_rejects_unknown_placeholder(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["metrics"]["revenue"]["sql"] += " AND {where}"
    with pytest.raises(ValidationError, match="placeholders"):
        Catalogue.model_validate(bad)


def test_rejects_metric_with_unknown_dimension(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["metrics"]["revenue"]["dimensions"].append("product_id")
    with pytest.raises(ValidationError, match="unknown dimensions"):
        Catalogue.model_validate(bad)


def test_every_template_runs_for_every_allowed_dimension(fixture_con):
    cat = load_catalogue()
    ctx = ToolContext(fixture_con, cat)
    for name, metric in cat.metrics.items():
        for dimension in [None, *metric.dimensions]:
            sql = render_sql(ctx, name, dimension)
            rows = fixture_con.execute(sql, {"months": ["2018-03"]}).fetchall()
            assert rows, (name, dimension)
            assert all(len(r) == 4 for r in rows), (name, dimension)
            assert {r[0] for r in rows} == {"2018-03"}


def test_every_metric_has_business_synonyms_and_the_grain_is_month():
    cat = load_catalogue()
    assert cat.grain == "month"
    assert all(m.also_called for m in cat.metrics.values())


def test_rejects_a_synonym_that_names_two_metrics(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["metrics"]["orders"]["also_called"] = ["sales"]  # already a revenue synonym
    with pytest.raises(ValidationError, match="already names"):
        Catalogue.model_validate(bad)


def test_rejects_a_synonym_that_is_another_metrics_name(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["metrics"]["revenue"]["also_called"] = ["Orders"]
    with pytest.raises(ValidationError, match="already names"):
        Catalogue.model_validate(bad)


def test_rejects_an_unknown_grain(raw_yaml):
    bad = copy.deepcopy(raw_yaml)
    bad["grain"] = "week"
    with pytest.raises(ValidationError):
        Catalogue.model_validate(bad)
