"""Argument checks shared by the tools.

Every value that reaches SQL is checked here first: metric and dimension names against
the catalogue, months against a strict 'YYYY-MM' pattern. Failures raise ToolError with
a message the planner or user can act on.
"""

from __future__ import annotations

import re

from app.catalogue import Metric
from app.tools.records import ToolContext, ToolError

MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_TOP_K = 20


def check_metric(ctx: ToolContext, metric: str) -> Metric:
    if metric not in ctx.catalogue.metrics:
        known = ", ".join(sorted(ctx.catalogue.metrics))
        raise ToolError(f"unknown metric {metric!r}; known metrics: {known}")
    return ctx.catalogue.metrics[metric]


def check_dimension(metric_name: str, metric: Metric, dimension: str | None) -> None:
    if dimension is None:
        if metric.requires_dimension:
            raise ToolError(
                f"{metric_name} needs a dimension; allowed: {', '.join(metric.dimensions)}"
            )
        return
    if dimension not in metric.dimensions:
        allowed = ", ".join(metric.dimensions)
        raise ToolError(f"{metric_name} cannot be split by {dimension!r}; allowed: {allowed}")


def check_month(month: str) -> None:
    if not isinstance(month, str) or not MONTH_PATTERN.match(month):
        raise ToolError(f"month must look like 'YYYY-MM', got {month!r}")


def check_two_months(month_a: str, month_b: str) -> None:
    check_month(month_a)
    check_month(month_b)
    if month_a == month_b:
        raise ToolError("month_a and month_b must differ")


def check_top_k(top_k: int) -> None:
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= MAX_TOP_K:
        raise ToolError(f"top_k must be an integer from 1 to {MAX_TOP_K}, got {top_k!r}")
