"""Is a change concentrated in one segment, beyond what that segment's size explains?

A big segment holds a big part of almost any change: credit card is about 78% of
orders, so it carries most of any broad drop. Ranking by contribution alone then
"finds" credit card every time. This module compares each segment's share of the
change with its share of the base (month_a):

    share_of_change_pct = contribution / overall change * 100   (signed: a segment
                          moving against the overall change gets a negative share)
    share_of_base_pct   = the segment's share of the base in month_a * 100:
                            additive  segment value / overall value
                            ratio     the segment's weight (share of the denominator)
                            share     the segment's share itself
    excess_share_pp     = share_of_change_pct - share_of_base_pct

For a share metric (payment mix) the overall change is 0 by construction, so a
segment's share of the change is |contribution| / sum of all |contributions|.

The LEAD segment is the one with the largest excess. The change is CONCENTRATED if
that excess is at least the catalogue's `breakdown.concentration_cutoff_pp`. If not,
the change is broad: no segment moved much more than its size suggests.

When segments overlap (an order in two categories), both shares are approximate;
the result's overlap_note already says so.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.tools.decompose import Contribution


@dataclass(frozen=True)
class SegmentShares:
    share_of_change_pct: float | None
    share_of_base_pct: float | None
    excess_share_pp: float | None


def segment_shares(contributions: list[Contribution], kind: str,
                   overall_value_a: float | None, overall_change: float
                   ) -> dict[str, SegmentShares]:
    """Shares of change and of base for every segment, by segment name."""
    total_abs = sum(abs(c.contribution) for c in contributions)
    out = {}
    for c in contributions:
        change: float | None
        base: float | None
        if kind == "share":
            change = abs(c.contribution) / total_abs * 100 if total_abs else None
            base = (c.value_a or 0.0) * 100
        else:
            change = c.contribution / overall_change * 100 if overall_change else None
            if kind == "ratio":
                base = (c.weight_a or 0.0) * 100
            else:
                base = (c.value_a or 0.0) / overall_value_a * 100 if overall_value_a else None
        excess = change - base if change is not None and base is not None else None
        out[c.segment] = SegmentShares(change, base, excess)
    return out


def lead_segment(shares: dict[str, SegmentShares]) -> str | None:
    """The segment with the largest excess share (ties: alphabetical), or None."""
    scored = [(s.excess_share_pp, name) for name, s in shares.items()
              if s.excess_share_pp is not None]
    if not scored:
        return None
    return min(scored, key=lambda t: (-t[0], t[1]))[1]
