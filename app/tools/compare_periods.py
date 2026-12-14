"""Tool: compare_periods. One metric in two months, with the change computed here.

The writer never does arithmetic (rule A), so this tool returns the change as named
fields:
  abs_change  value_b - value_a, in the metric's unit
  pct_change  (value_b - value_a) / |value_a| * 100, in percent; None if value_a is 0
              or either value is undefined
"""

from __future__ import annotations

from app.tools.query import OVERALL_SEGMENT, cell_value, run_metric
from app.tools.records import QueryRecord, ToolContext, ToolError, make_query_id, rnd
from app.tools.validate import check_dimension, check_metric, check_two_months

TOOL_NAME = "compare_periods"


def change_fields(value_a: float | None, value_b: float | None) -> dict:
    """value_a, value_b, abs_change and pct_change, rounded for storage."""
    abs_change = pct_change = None
    if value_a is not None and value_b is not None:
        abs_change = value_b - value_a
        if value_a != 0:
            pct_change = abs_change / abs(value_a) * 100
    return {
        "value_a": rnd(value_a),
        "value_b": rnd(value_b),
        "abs_change": rnd(abs_change),
        "pct_change": rnd(pct_change),
    }


def compare_periods(
    ctx: ToolContext, metric: str, month_a: str, month_b: str, dimension: str | None = None
) -> QueryRecord:
    m = check_metric(ctx, metric)
    check_dimension(metric, m, dimension)
    check_two_months(month_a, month_b)

    table, sql = run_metric(ctx, metric, dimension, [month_a, month_b])
    for month in (month_a, month_b):
        if month not in table:
            raise ToolError(f"no orders found in {month}")
    cells_a, cells_b = table[month_a], table[month_b]

    result: dict = {
        "metric": metric, "label": m.label, "unit": m.unit,
        "month_a": month_a, "month_b": month_b,
    }
    if dimension is None:
        result.update(change_fields(
            cell_value(m.kind, cells_a[OVERALL_SEGMENT]),
            cell_value(m.kind, cells_b[OVERALL_SEGMENT]),
        ))
    else:
        segments = [
            {"segment": seg, **change_fields(
                cell_value(m.kind, cells_a.get(seg)), cell_value(m.kind, cells_b.get(seg)))}
            for seg in sorted(set(cells_a) | set(cells_b))
        ]
        segments.sort(key=lambda s: (s["abs_change"] is None, -abs(s["abs_change"] or 0)))
        result["dimension"] = dimension
        result["segments"] = segments

    args = {"metric": metric, "month_a": month_a, "month_b": month_b, "dimension": dimension}
    return QueryRecord(
        query_id=make_query_id(TOOL_NAME, args),
        tool=TOOL_NAME,
        args=args,
        sql=[sql],
        params={"months": [month_a, month_b]},
        result=result,
    )
