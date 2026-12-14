"""Split a metric's change between two months into per-segment contributions.

Pure functions, no database: easy to test by hand. breakdown_change calls these.
The same formulas are written in catalogue/metrics.yaml under `decompositions`.

Additive metrics (revenue, orders, active_customers):
    contribution = segment value in month b - segment value in month a

Ratio metrics (aov, freight_ratio, avg_delivery_days, late_rate, avg_review_score,
cancellation_rate). With w = segment weight (its denominator / overall denominator),
r = segment rate, subscript 0 = month a, 1 = month b, R0 = overall rate in month a:
    rate_effect        = (r1 - r0) * w0
    mix_effect         = (w1 - w0) * (r0 - R0)
    interaction_effect = (w1 - w0) * (r1 - r0)
    contribution       = rate_effect + mix_effect + interaction_effect
                       = w1 * (r1 - R0) - w0 * (r0 - R0)
  Summed over segments that partition the denominator, that is
  sum(w1 r1) - sum(w0 r0) - R0 * (sum(w1) - sum(w0)) = R1 - R0 - 0 = the overall change.
  Without the interaction term the parts would be short by sum((w1 - w0)(r1 - r0)).
  A segment present in only one month has no rate in the other month, so its whole
  contribution is mix effect: w1 * (r1 - R0) if new, -w0 * (r0 - R0) if gone.

Share metrics (payment_mix_share):
    contribution = segment share in month b - segment share in month a

Contribution is arithmetic attribution. It says where the change sits, not why.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.tools.query import Cell


@dataclass(frozen=True)
class Contribution:
    segment: str
    value_a: float | None
    value_b: float | None
    contribution: float
    # Ratio metrics only:
    rate_effect: float | None = None
    mix_effect: float | None = None
    interaction_effect: float | None = None
    weight_a: float | None = None
    weight_b: float | None = None


def additive(seg_a: dict[str, Cell], seg_b: dict[str, Cell]) -> list[Contribution]:
    out = []
    for segment in sorted(set(seg_a) | set(seg_b)):
        a = seg_a[segment].numerator if segment in seg_a else 0.0
        b = seg_b[segment].numerator if segment in seg_b else 0.0
        out.append(Contribution(segment, a, b, b - a))
    return out


def share(seg_a: dict[str, Cell], seg_b: dict[str, Cell]) -> list[Contribution]:
    def _share(cells: dict[str, Cell], segment: str) -> float:
        cell = cells.get(segment)
        return cell.numerator / cell.denominator if cell and cell.denominator else 0.0

    out = []
    for segment in sorted(set(seg_a) | set(seg_b)):
        a, b = _share(seg_a, segment), _share(seg_b, segment)
        out.append(Contribution(segment, a, b, b - a))
    return out


def rate_mix(
    seg_a: dict[str, Cell], seg_b: dict[str, Cell], overall_a: Cell, overall_b: Cell
) -> list[Contribution]:
    """Rate/mix/interaction decomposition. Overall denominators must be non-zero."""
    if not overall_a.denominator or not overall_b.denominator:
        raise ValueError("overall denominator is zero; the metric is undefined")
    big_r0 = overall_a.numerator / overall_a.denominator

    def _weight_rate(cells: dict[str, Cell], segment: str, total: float):
        cell = cells.get(segment)
        if cell is None or not cell.denominator:
            return 0.0, None
        return cell.denominator / total, cell.numerator / cell.denominator

    out = []
    for segment in sorted(set(seg_a) | set(seg_b)):
        w0, r0 = _weight_rate(seg_a, segment, overall_a.denominator)
        w1, r1 = _weight_rate(seg_b, segment, overall_b.denominator)
        if r0 is None and r1 is None:
            continue  # no base in either month: nothing to attribute
        if r0 is None:  # new segment
            rate, mix, inter = 0.0, w1 * (r1 - big_r0), 0.0
        elif r1 is None:  # segment gone
            rate, mix, inter = 0.0, -w0 * (r0 - big_r0), 0.0
        else:
            rate = (r1 - r0) * w0
            mix = (w1 - w0) * (r0 - big_r0)
            inter = (w1 - w0) * (r1 - r0)
        out.append(Contribution(segment, r0, r1, rate + mix + inter, rate, mix, inter, w0, w1))
    return out


def rank(contributions: list[Contribution]) -> list[Contribution]:
    """Largest |contribution| first; ties broken by segment name so output is stable."""
    return sorted(contributions, key=lambda c: (-abs(c.contribution), c.segment))
