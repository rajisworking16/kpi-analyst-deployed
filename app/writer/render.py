"""Write each menu claim as sentences, from stored results. Deterministic; no model.

Every sentence below is fixed wording in this file. Every number in it comes from a
result field, formatted and rounded by app/writer/fields.py (the citation checker's
rounding rule), and every sentence gets a [q:<id>] marker for its result. So a number
can't be unsupported or uncited unless this file has a bug; the checker still runs on
every draft to catch one.

Direction words come from the sign of the stored change ("rose", "fell", "did not
change"); values are printed without sign.

Breakdown sentences follow the result's own judgement (breakdown_change `lead`,
`concentrated`): if concentrated, the lead segment comes first, with its share of
the change next to its share of the base; if not, the sentence says the change is
broad and names no segment. Segments "moved most"; nothing here says a segment
caused a change.
"""

from __future__ import annotations

import re
from typing import Any

from app.tools.records import QueryRecord
from app.writer.claims import Claim, Claims, find_segment
from app.writer.fields import format_value


def add_markers(text: str, ids: list[str]) -> str:
    """Put "[q:a] [q:b]" before the sentence's final punctuation (or add a full stop)."""
    text = text.strip()
    if not ids:
        return text
    markers = " ".join(f"[q:{i}]" for i in ids)
    m = re.search(r"[.!?]+$", text)
    if m:
        return f"{text[:m.start()].rstrip()} {markers}{m.group(0)}"
    return f"{text} {markers}."


_FROM_RESULT = object()


def _v(res: dict[str, Any], field: str, value: Any = _FROM_RESULT) -> str:
    """Formatted value of `field` (or of `value`, formatted as that kind of field).
    An undefined value (None: e.g. a rate with no orders) is written "not available"."""
    if value is _FROM_RESULT:
        value = res.get(field)
    if value is None:
        return "not available"
    return format_value(value, field, res.get("unit"))


def _direction(change: float | None) -> str:
    if not change:
        return "did not change"
    return "rose" if change > 0 else "fell"


def _dimension(res: dict[str, Any], record: QueryRecord) -> str:
    return str(res.get("dimension") or record.args.get("dimension") or "segment"
               ).replace("_", " ")


def _label(res: dict[str, Any]) -> str:
    return str(res.get("label") or res.get("metric") or "The metric")


def _level(res, record, claim) -> list[str]:
    return [f"{_label(res)} in {res['month']} was {_v(res, 'value')}."]


def _segment_value(res, record, claim) -> list[str]:
    seg = find_segment(record, claim.segment or "")
    assert seg is not None  # parse_claims rejected a claim naming an unknown segment
    return [f"{_label(res)} for {seg['segment']} ({_dimension(res, record)}) in "
            f"{res['month']} was {_v(res, 'value', seg['value'])}."]


def _list(res, record, claim) -> list[str]:
    segs = res["segments"][: claim.n or 3]
    items = ", ".join(f"{s['segment']} {_v(res, 'value', s['value'])}" for s in segs)
    return [f"{_label(res)} in {res['month']} by {_dimension(res, record)}: {items}."]


def _change(res, record, claim) -> list[str]:
    change = res.get("overall_change", res.get("abs_change"))
    pct = res.get("overall_pct_change", res.get("pct_change"))
    text = (f"{_label(res)} {_direction(change)} from {_v(res, 'value_a')} in "
            f"{res['month_a']} to {_v(res, 'value_b')} in {res['month_b']}")
    if change:
        text += f", a change of {_v(res, 'abs_change', change)}"
        if pct is not None:
            text += f" ({_v(res, 'pct_change', pct)})"
    return [text + "."]


def _lead_sentence(res, record) -> str:
    lead, dim = res["lead"], _dimension(res, record)
    if res.get("method") == "share":
        return (f"By {dim}, {lead['segment']} moved most: its share "
                f"{_direction(lead['contribution'])} from "
                f"{_v(res, 'value_a', lead['value_a'])} to "
                f"{_v(res, 'value_b', lead['value_b'])}.")
    text = (f"By {dim}, {lead['segment']} moved most, a change of "
            f"{_v(res, 'contribution', lead['contribution'])}")
    if res.get("partition") and "share_of_change_pct" in lead:
        text += (f": {_v(res, 'share_of_change_pct', lead['share_of_change_pct'])} of the "
                 f"change, against {_v(res, 'share_of_change_pct', lead['share_of_base_pct'])}"
                 " of the base")
    return text + "."


def _breakdown(res, record, claim) -> list[str]:
    dim = _dimension(res, record)
    if not res.get("concentrated") or "lead" not in res:
        out = [f"By {dim}, the change was broad: no {dim} moved much more than its share "
               "of the base would suggest."]
    else:
        out = [_lead_sentence(res, record)]
        others = [s for s in res.get("segments", [])
                  if s["segment"] != res["lead"]["segment"]][: (claim.n or 1) - 1]
        if others:
            items = " and ".join(
                f"{s['segment']} ({_v(res, 'contribution', s['contribution'])})"
                for s in others)
            out.append(f"The next largest moves by {dim} were {items}.")
    if res.get("overlap_note"):
        out.append(f"Segments overlap here (an order can be in more than one {dim}), so "
                   "their parts don't add up to the total.")
    return out


WRITERS = {"level": _level, "segment_value": _segment_value, "list": _list,
           "change": _change, "breakdown": _breakdown}


def render_claim(claim: Claim, records: dict[str, QueryRecord]) -> list[str]:
    record = records[claim.q_id]
    sentences = WRITERS[claim.type](record.result, record, claim)
    return [add_markers(s, [claim.q_id]) for s in sentences]


def render_claims(claims: Claims, records: dict[str, QueryRecord]) -> str:
    seen, out = set(), []
    for claim in claims.claims:
        for sentence in render_claim(claim, records):
            key = re.sub(r"\s*\[q:[^\]]+\]", "", sentence)
            if key not in seen:  # e.g. the same overall change from two breakdowns
                seen.add(key)
                out.append(sentence)
    return " ".join(out)
