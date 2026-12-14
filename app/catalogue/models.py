"""Pydantic models for catalogue/metrics.yaml.

Why: the catalogue is the only source of SQL (hard rule 2), so it is validated hard at
load time. A bad file fails on startup, not halfway through answering a question.
What is checked:
  * every dimension column is in an allowlist of `order_lines` columns
  * every metric names only dimensions that exist
  * every SQL template has the `{segment}` placeholder and the `$months` parameter,
    and no other `{...}` placeholder
  * business synonyms (`also_called`) are unique: one term never names two metrics
    or two dimensions, and never another metric's or dimension's name
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Columns of the order_lines view that may be used as a dimension. Anything else is
# refused, even if the YAML names it.
DIMENSION_COLUMN_ALLOWLIST = frozenset(
    {"category", "customer_state", "seller_state", "seller_id", "payment_type"}
)
SEGMENT_PLACEHOLDER = "{segment}"
MONTHS_PARAM = "$months"


class Dimension(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    column: str
    level: Literal["item", "order"]
    description: str
    also_called: list[str] = Field(default_factory=list)  # business synonyms

    @model_validator(mode="after")
    def _column_allowed(self) -> Dimension:
        if self.column not in DIMENSION_COLUMN_ALLOWLIST:
            raise ValueError(f"dimension column {self.column!r} is not in the allowlist")
        return self


class Metric(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    description: str
    also_called: list[str] = Field(default_factory=list)  # business synonyms
    unit: Literal["BRL", "count", "ratio", "days", "score"]
    kind: Literal["additive", "ratio", "share"]
    slice_level: Literal["item", "order"]
    dimensions: list[str]
    requires_dimension: bool = False
    sql: str

    @model_validator(mode="after")
    def _template_shape(self) -> Metric:
        if SEGMENT_PLACEHOLDER not in self.sql:
            raise ValueError(f"sql must contain {SEGMENT_PLACEHOLDER}")
        if MONTHS_PARAM not in self.sql:
            raise ValueError(f"sql must bind {MONTHS_PARAM}")
        others = set(re.findall(r"\{[^}]*\}", self.sql)) - {SEGMENT_PLACEHOLDER}
        if others:
            raise ValueError(f"sql has unknown placeholders: {sorted(others)}")
        if self.requires_dimension and not self.dimensions:
            raise ValueError("requires_dimension is set but no dimensions are allowed")
        return self


class BreakdownRules(BaseModel):
    """How breakdown_change decides whether a change is concentrated or broad."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    concentration_cutoff_pp: float = Field(gt=0, le=100)
    rule: str


class Catalogue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int
    grain: Literal["month"]  # the only time grain the data and tools support
    decompositions: dict[Literal["additive", "ratio", "share"], str]
    breakdown: BreakdownRules
    dimensions: dict[str, Dimension]
    metrics: dict[str, Metric]

    @model_validator(mode="after")
    def _dimensions_exist(self) -> Catalogue:
        for name, metric in self.metrics.items():
            unknown = set(metric.dimensions) - set(self.dimensions)
            if unknown:
                raise ValueError(f"metric {name!r} names unknown dimensions {sorted(unknown)}")
        return self

    @model_validator(mode="after")
    def _synonyms_unambiguous(self) -> Catalogue:
        for kind, items in (("metric", self.metrics), ("dimension", self.dimensions)):
            owner: dict[str, str] = {name.lower(): name for name in items}
            for name, item in items.items():
                for term in item.also_called:
                    key = term.strip().lower()
                    if key in owner and owner[key] != name:
                        raise ValueError(f"{kind} synonym {term!r} of {name!r} already "
                                         f"names {owner[key]!r}")
                    owner[key] = name
        return self
