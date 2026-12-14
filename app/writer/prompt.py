"""Writer prompt: tool results -> claims picked from a fixed menu (app/writer/claims.py).

The model sees NO values. For each result it sees what was measured, the claim types
that fit it, segment names (not ids), and, for a breakdown, the tool's own judgement:
whether the change is concentrated and which segment leads (breakdown_change, rule
in catalogue/metrics.yaml). Results are listed with concentrated breakdowns first, by
the tool's `concentration_pp`, so the answer leads with the clearest finding. The
ordering uses only tool fields; the writer computes nothing.
"""

from __future__ import annotations

from app.tools.records import QueryRecord
from app.writer.claims import allowed_types

MAX_SEGMENT_NAMES = 30

SYSTEM = """You choose what an answer about business metrics says. You do not write
sentences or numbers: the system writes them from the query results.

You get the question and some query results. For each result you see its id, what it
measured, and the claim types it allows. Answer with claims from this menu:

  {"type": "level", "q_id": ID}                    one metric value
  {"type": "segment_value", "q_id": ID, "segment": NAME}   one named segment's value
  {"type": "list", "q_id": ID, "n": 1-5}           the first n segments' values
  {"type": "change", "q_id": ID}                   how the metric changed between months
  {"type": "breakdown", "q_id": ID, "n": 1-3}      where the change sits: the system
                                                   names the lead segment, or says the
                                                   change was broad

RULES
1. Use only the claim types listed for each result, and only its segment names.
2. A question about one value: one level or segment_value claim.
3. A question about a change: a change claim.
4. A "why" question: one change claim, then a breakdown claim for each result marked
   "concentrated: yes", in the order listed (n: 2). If none is concentrated, one
   breakdown claim for the first result (the system will say the change was broad).
5. If the question states a number, still answer from the results only.
6. At most five claims.

OUTPUT: one JSON object and nothing else, for example:
{"claims": [{"type": "change", "q_id": "ab12cd34"},
            {"type": "breakdown", "q_id": "ab12cd34", "n": 2}]}
"""

RETRY = """Your previous output was rejected: {reason}.
Fix every problem listed and return the answer again as {{"claims": [...]}}, using only
the claim types and segment names listed for each result.

PREVIOUS OUTPUT (first part):
{previous}"""


def _has_digit(name: str) -> bool:
    return any(ch.isdigit() for ch in name)


def _lines(record: QueryRecord) -> list[str]:
    res, args = record.result, record.args
    what = str(res.get("label") or args.get("metric", ""))
    if args.get("dimension"):
        what += f" by {args['dimension']}"
    lines = [f"measures: {what}", f"claim types: {', '.join(allowed_types(record))}"]
    if record.tool == "get_metric" and res.get("segments"):
        names = [str(s["segment"]) for s in res["segments"][:MAX_SEGMENT_NAMES]]
        lines.append("segments: " + ", ".join(n for n in names if not _has_digit(n)))
    if record.tool == "breakdown_change":
        concentrated = bool(res.get("concentrated"))
        lines.append(f"concentrated: {'yes' if concentrated else 'no'}")
        lead = (res.get("lead") or {}).get("segment")
        if concentrated and lead:
            lines.append(f"lead segment: {'(an id)' if _has_digit(str(lead)) else lead}")
    return ["  " + line for line in lines]


def _order_key(record: QueryRecord) -> tuple[int, float]:
    res = record.result
    if record.tool != "breakdown_change":
        return (1, 0.0)
    return (0 if res.get("concentrated") else 1, -(res.get("concentration_pp") or 0.0))


def format_records(records: list[QueryRecord]) -> str:
    ordered = sorted(records, key=_order_key)  # stable for ties
    return "\n\n".join(f"id {r.query_id} ({r.tool})\n" + "\n".join(_lines(r))
                       for r in ordered)


def build_writer_prompt(question: str, records: list[QueryRecord]) -> tuple[str, str]:
    return SYSTEM, f"QUESTION: {question}\n\nRESULTS:\n{format_records(records)}"


def build_retry_prompt(question: str, records: list[QueryRecord], previous: str,
                       reason: str) -> tuple[str, str]:
    system, user = build_writer_prompt(question, records)
    return system, user + "\n\n" + RETRY.format(reason=reason, previous=previous[:800])
