"""Typed tools over the metric catalogue. The planner may call only these.

Each tool takes a ToolContext plus validated arguments and returns a QueryRecord
(the exact SQL run, its parameters, and every result value, derived ones included).
"""

from collections.abc import Callable

from app.tools.breakdown_change import breakdown_change
from app.tools.compare_periods import compare_periods
from app.tools.get_metric import get_metric
from app.tools.list_metrics import list_metrics
from app.tools.records import QueryRecord, ToolContext, ToolError

TOOLS: dict[str, Callable[..., QueryRecord]] = {
    "list_metrics": list_metrics,
    "get_metric": get_metric,
    "compare_periods": compare_periods,
    "breakdown_change": breakdown_change,
}

__all__ = [
    "TOOLS", "QueryRecord", "ToolContext", "ToolError",
    "breakdown_change", "compare_periods", "get_metric", "list_metrics",
]
