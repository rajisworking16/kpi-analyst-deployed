"""Tool: breakdown_change. Which segments the change in a metric sits in, ranked.

Contribution formulas (also in catalogue/metrics.yaml `decompositions`, and derived
in app/tools/decompose.py):
  additive  contribution = the segment's absolute change (value_b - value_a)
  ratio     contribution = rate_effect + mix_effect + interaction_effect, where
              rate_effect        = (r1 - r0) * w0
              mix_effect         = (w1 - w0) * (r0 - R0)
              interaction_effect = (w1 - w0) * (r1 - r0)
            w = segment's share of the overall denominator, r = segment rate,
            R0 = overall rate in month_a. All three parts are returned.
  share     contribution = change in the segment's share
Segments are ranked by |contribution|; the top `top_k` are returned, and the rest are
summed into `other_segments_contribution`.

Concentrated or broad (app/tools/concentration.py, cutoff in the catalogue): each
returned segment also carries share_of_change_pct, share_of_base_pct and
excess_share_pp. `lead` is the segment (of all, not only the top_k) whose share of
the change most exceeds its share of the base, `concentration_pp` is that excess, and
`concentrated` is true when it reaches the catalogue cutoff. Answers lead with `lead`
when concentrated, and call the change broad when not.

Overlap: when an order-level metric (orders, aov, rates) is split by an item-level
dimension (category, seller_id, seller_state), an order with items in two segments
counts in both, so segment parts do not add up to the overall figure. The tool checks
this from the data: if segment numerators and denominators do not sum to the overall
ones, `partition` is false and an `overlap_note` is returned; the shares of change and
of base are then approximate (both count overlapping orders more than once).

This tool never claims causes. `caveat` says so in every result.
"""

from __future__ import annotations

import math

from app.tools import decompose
from app.tools.compare_periods import change_fields
from app.tools.concentration import SegmentShares, lead_segment, segment_shares
from app.tools.query import OVERALL_SEGMENT, Cell, cell_value, run_metric
from app.tools.records import QueryRecord, ToolContext, ToolError, make_query_id, rnd
from app.tools.validate import check_dimension, check_metric, check_top_k, check_two_months

TOOL_NAME = "breakdown_change"
CAVEAT = "Contributions are arithmetic attribution of the change, not causes."
OVERLAP_NOTE = (
    "Segments overlap: an order with items in more than one {dimension} counts in each, "
    "so segment contributions do not add up to the overall change."
)


def _sums_match(segments: dict[str, Cell], overall: Cell, kind: str) -> bool:
    def close(x: float, y: float) -> bool:
        return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)

    if not close(sum(c.numerator for c in segments.values()), overall.numerator):
        return False
    if kind == "ratio":
        total_den = sum(c.denominator or 0 for c in segments.values())
        return close(total_den, overall.denominator or 0)
    return True


def _shares_fields(s: SegmentShares) -> dict:
    return {k: rnd(v) for k, v in (("share_of_change_pct", s.share_of_change_pct),
                                   ("share_of_base_pct", s.share_of_base_pct),
                                   ("excess_share_pp", s.excess_share_pp)) if v is not None}


def _segment_row(c: decompose.Contribution, kind: str, shares: SegmentShares) -> dict:
    row = {
        "segment": c.segment,
        "value_a": rnd(c.value_a),
        "value_b": rnd(c.value_b),
        "contribution": rnd(c.contribution),
    }
    if kind == "ratio":
        row.update({
            "rate_effect": rnd(c.rate_effect),
            "mix_effect": rnd(c.mix_effect),
            "interaction_effect": rnd(c.interaction_effect),
            "weight_a": rnd(c.weight_a),
            "weight_b": rnd(c.weight_b),
        })
    row.update(_shares_fields(shares))
    return row


def breakdown_change(
    ctx: ToolContext, metric: str, month_a: str, month_b: str, dimension: str, top_k: int = 5
) -> QueryRecord:
    m = check_metric(ctx, metric)
    if dimension is None:
        raise ToolError("breakdown_change needs a dimension")
    check_dimension(metric, m, dimension)
    check_two_months(month_a, month_b)
    check_top_k(top_k)
    months = [month_a, month_b]

    seg_table, seg_sql = run_metric(ctx, metric, dimension, months)
    for month in months:
        if month not in seg_table:
            raise ToolError(f"no orders found in {month}")
    seg_a, seg_b = seg_table[month_a], seg_table[month_b]
    sqls = [seg_sql]

    result: dict = {
        "metric": metric, "label": m.label, "unit": m.unit, "dimension": dimension,
        "month_a": month_a, "month_b": month_b, "method": m.kind,
    }

    if m.kind == "share":
        # Shares in a month sum to 1 by construction: always a partition, and the
        # overall "change" is 0, so there is no overall value to report.
        contributions = decompose.share(seg_a, seg_b)
        partition, overall_change, overall_value_a = True, 0.0, None
    else:
        overall_table, overall_sql = run_metric(ctx, metric, None, months)
        sqls.append(overall_sql)
        over_a = overall_table[month_a][OVERALL_SEGMENT]
        over_b = overall_table[month_b][OVERALL_SEGMENT]
        value_a, value_b = cell_value(m.kind, over_a), cell_value(m.kind, over_b)
        if value_a is None or value_b is None:
            raise ToolError(f"{metric} is undefined in one of the months (no base)")
        overall_change, overall_value_a = value_b - value_a, value_a
        fields = change_fields(value_a, value_b)
        result.update({
            "value_a": fields["value_a"],
            "value_b": fields["value_b"],
            "overall_change": fields["abs_change"],
            "overall_pct_change": fields["pct_change"],
        })

        if m.kind == "additive":
            contributions = decompose.additive(seg_a, seg_b)
        else:
            contributions = decompose.rate_mix(seg_a, seg_b, over_a, over_b)
        partition = _sums_match(seg_a, over_a, m.kind) and _sums_match(seg_b, over_b, m.kind)

    ranked = decompose.rank(contributions)
    top, rest = ranked[:top_k], ranked[top_k:]
    shares = segment_shares(ranked, m.kind, overall_value_a, overall_change)
    lead = lead_segment(shares)
    cutoff = ctx.catalogue.breakdown.concentration_cutoff_pp
    excess = shares[lead].excess_share_pp if lead else None
    if lead:
        lead_c = next(c for c in ranked if c.segment == lead)
        result["lead"] = {"segment": lead, "value_a": rnd(lead_c.value_a),
                          "value_b": rnd(lead_c.value_b),
                          "contribution": rnd(lead_c.contribution),
                          **_shares_fields(shares[lead])}
    result.update({
        "concentration_pp": rnd(excess) if excess is not None else None,
        "concentrated": excess is not None and excess >= cutoff,
        "concentration_cutoff_pp": cutoff,
    })
    result.update({
        "segments": [_segment_row(c, m.kind, shares[c.segment]) for c in top],
        "segments_considered": len(ranked),
        "other_segments_contribution": rnd(sum(c.contribution for c in rest)),
        "contributions_sum": rnd(sum(c.contribution for c in ranked)),
        "partition": partition,
        "caveat": CAVEAT,
    })
    if not partition:
        result["overlap_note"] = OVERLAP_NOTE.format(dimension=dimension)

    args = {"metric": metric, "month_a": month_a, "month_b": month_b,
            "dimension": dimension, "top_k": top_k}
    return QueryRecord(
        query_id=make_query_id(TOOL_NAME, args),
        tool=TOOL_NAME,
        args=args,
        sql=sqls,
        params={"months": months},
        result=result,
    )
