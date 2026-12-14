"""Render a catalogue SQL template and run it. The only module that executes metric SQL.

How SQL is built (hard rule 2: the LLM never writes SQL):
  * the template comes from catalogue/metrics.yaml, unchanged
  * `{segment}` is replaced with an expression built from an allowlisted column
    (checked in app/catalogue/models.py), or with the literal 'all'
  * months are passed as a bound parameter ($months), never pasted into the text

The result is a table of Cells keyed by period, then segment.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.tools.records import ToolContext


@dataclass(frozen=True)
class Cell:
    """One (period, segment) row: numerator, and denominator (None for additive)."""

    numerator: float
    denominator: float | None


# period -> segment -> Cell
MetricTable = dict[str, dict[str, Cell]]

OVERALL_SEGMENT = "all"


def segment_expression(ctx: ToolContext, dimension: str | None) -> str:
    """SQL for the segment column. Only catalogue columns can reach this string."""
    if dimension is None:
        return f"'{OVERALL_SEGMENT}'"
    column = ctx.catalogue.dimensions[dimension].column
    return f"COALESCE(CAST({column} AS VARCHAR), 'unknown')"


def render_sql(ctx: ToolContext, metric: str, dimension: str | None) -> str:
    template = ctx.catalogue.metrics[metric].sql
    return template.replace("{segment}", segment_expression(ctx, dimension))


def run_metric(
    ctx: ToolContext, metric: str, dimension: str | None, months: list[str]
) -> tuple[MetricTable, str]:
    """Run one metric for the given months. Returns (table, rendered SQL)."""
    sql = render_sql(ctx, metric, dimension)
    rows = ctx.con.execute(sql, {"months": months}).fetchall()
    table: MetricTable = {}
    for period, segment, numerator, denominator in rows:
        table.setdefault(period, {})[segment] = Cell(
            numerator=float(numerator or 0),
            denominator=None if denominator is None else float(denominator),
        )
    return table, sql


def cell_value(kind: str, cell: Cell | None) -> float | None:
    """The metric value of one cell. None when undefined (no rows, or zero base)."""
    if cell is None:
        return None
    if kind == "additive":
        return cell.numerator
    if not cell.denominator:
        return None
    return cell.numerator / cell.denominator
