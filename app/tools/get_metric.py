"""Tool: get_metric. One metric for one month, optionally split by a dimension."""

from __future__ import annotations

from typing import Any

from app.tools.query import OVERALL_SEGMENT, cell_value, run_metric
from app.tools.records import QueryRecord, ToolContext, ToolError, make_query_id, rnd
from app.tools.validate import check_dimension, check_metric, check_month

TOOL_NAME = "get_metric"


def get_metric(
    ctx: ToolContext, metric: str, month: str, dimension: str | None = None
) -> QueryRecord:
    m = check_metric(ctx, metric)
    check_dimension(metric, m, dimension)
    check_month(month)

    table, sql = run_metric(ctx, metric, dimension, [month])
    if month not in table:
        raise ToolError(f"no orders found in {month}")
    cells = table[month]

    result: dict = {"metric": metric, "label": m.label, "unit": m.unit, "month": month}
    if dimension is None:
        result["value"] = rnd(cell_value(m.kind, cells[OVERALL_SEGMENT]))
    else:
        segments: list[dict[str, Any]] = [
            {"segment": seg, "value": rnd(cell_value(m.kind, cell))}
            for seg, cell in cells.items()
        ]
        # Largest value first; undefined values last; then by name for stable output.
        segments.sort(key=lambda s: (s["value"] is None, -(s["value"] or 0), s["segment"]))
        result["dimension"] = dimension
        result["segments"] = segments

    args = {"metric": metric, "month": month, "dimension": dimension}
    return QueryRecord(
        query_id=make_query_id(TOOL_NAME, args),
        tool=TOOL_NAME,
        args=args,
        sql=[sql],
        params={"months": [month]},
        result=result,
    )
