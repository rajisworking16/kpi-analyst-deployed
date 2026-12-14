"""Tool: list_metrics. Describes what the catalogue can answer. Runs no SQL.

The planner uses this to decide between a tool call and a refusal; the result is also
a QueryRecord so the writer can cite metric definitions like any other fact.
"""

from __future__ import annotations

from app.tools.records import QueryRecord, ToolContext, make_query_id

TOOL_NAME = "list_metrics"


def list_metrics(ctx: ToolContext) -> QueryRecord:
    metrics = [
        {
            "metric": name,
            "label": m.label,
            "description": m.description,
            "unit": m.unit,
            "kind": m.kind,
            "dimensions": list(m.dimensions),
            "requires_dimension": m.requires_dimension,
        }
        for name, m in ctx.catalogue.metrics.items()
    ]
    return QueryRecord(
        query_id=make_query_id(TOOL_NAME, {}),
        tool=TOOL_NAME,
        args={},
        sql=[],
        params={},
        result={"metrics": metrics},
    )
