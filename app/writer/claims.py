"""The writer's output: claims chosen from a fixed menu. The model writes no sentence.

The model returns JSON only, for example:

    {"claims": [{"type": "change", "q_id": "3fa9c2d1"},
                {"type": "breakdown", "q_id": "3fa9c2d1", "n": 2}]}

The menu (app/writer/render.py writes each sentence, from the stored result):
  level          get_metric, one value         "Revenue in 2018-05 was R$ 977,544.69."
  segment_value  get_metric by a dimension,    "Average order value for SP (customer
                 one named segment              state) in 2018-05 was R$ 140.20."
  list           get_metric by a dimension,    "... by customer state: AC R$ 682.45,
                 the first n segments (1-5)     MS R$ 225.52."
  change         compare_periods, or a         "Revenue fell from R$ X in 2018-04 to
                 breakdown's overall change     R$ Y in 2018-05, a change of R$ Z (4.9%)."
  breakdown      breakdown_change, n (1-3)     concentrated: the lead segment and how
                 segments                       its share of the change compares with
                                                its share of the base, then the next
                                                segments; broad: says so, names none
Why a menu: free-text templates with slots failed in 5 to 13 of 20 tuning answers
over four iterations (AI_WORKFLOW.md); a 7B model kept typing numbers and segment
names into templates and mismatching slots. Picking from a menu can't do either.

`parse_claims` rejects the output (WriterOutputError, listing every problem, for the
one retry) when it is not JSON in this shape, when a type or id is unknown, when a
type doesn't fit its result (e.g. `list` on a result without segments), when n is out
of range, or when a named segment is not in the result. More than MAX_CLAIMS claims
are cut to MAX_CLAIMS, and exact repeats are dropped: neither can add a number.

`cover_every_metric` runs after a valid parse: a metric the planner fetched but the
model left out (e.g. the second metric of "why did revenue drop and late deliveries
rise?") gets default claims from its first result in `order_key` order (concentrated
breakdowns first, the same order the writer prompt uses): change and breakdown (n 3)
for a breakdown, change for a comparison, level, or else the first 3 segments. Code
adds them, so they can't fail or add a number.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.tools.records import QueryRecord

MAX_CLAIMS = 6
TOOL_RECORD_KEYS = {"tool", "result", "id", "query_id", "sql", "args"}
ClaimType = Literal["level", "segment_value", "list", "change", "breakdown"]


class WriterOutputError(ValueError):
    """The model's output can't be rendered. The message says why, for the retry."""


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    type: ClaimType
    q_id: str
    n: int | None = None
    segment: str | None = None


class Claims(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim] = Field(min_length=1)


def allowed_types(record: QueryRecord) -> list[str]:
    """The claim types that fit this result."""
    res = record.result
    if record.tool == "get_metric":
        return ["segment_value", "list"] if res.get("segments") else ["level"]
    if record.tool == "compare_periods":
        return ["change"]
    if record.tool == "breakdown_change":
        return ["change", "breakdown"] if "overall_change" in res else ["breakdown"]
    return []


def find_segment(record: QueryRecord, name: str) -> dict | None:
    """The segment row named `name` (case and spaces/underscores ignored), or None."""
    def norm(s: str) -> str:
        return s.strip().lower().replace(" ", "_")
    return next((s for s in record.result.get("segments") or []
                 if norm(str(s.get("segment"))) == norm(name)), None)


def _claim_errors(i: int, c: Claim, records: dict[str, QueryRecord]) -> list[str]:
    where = f"claim {i + 1} ({c.type})"
    record = records.get(c.q_id)
    if record is None:
        return [f"{where}: unknown result id {c.q_id!r}"]
    types = allowed_types(record)
    if c.type not in types:
        return [f"{where}: result {c.q_id} allows only {', '.join(types) or 'nothing'}"]
    errors = []
    limit = {"list": 5, "breakdown": 3}.get(c.type)
    if limit and not (c.n is None or 1 <= c.n <= limit):
        errors.append(f"{where}: n must be 1 to {limit}")
    if c.type == "segment_value":
        if not c.segment:
            errors.append(f"{where}: needs a segment name")
        elif find_segment(record, c.segment) is None:
            names = ", ".join(str(s["segment"]) for s in record.result["segments"])
            errors.append(f"{where}: no segment {c.segment!r}; segments are: {names}")
    return errors


def parse_claims(raw: str, records: dict[str, QueryRecord]) -> Claims:
    """Claims from the model's raw output, or WriterOutputError listing every problem."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise WriterOutputError("output is not valid JSON") from None
    if isinstance(data, dict) and "claims" not in data and TOOL_RECORD_KEYS & data.keys():
        raise WriterOutputError("output is a copy of a query result, not claims; return "
                                '{"claims": [...]}')
    try:
        claims = Claims.model_validate(data)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}"
                             for err in e.errors()[:5])
        raise WriterOutputError(f'output is not {{"claims": [...]}} from the menu: {problems}'
                                ) from None
    claims.claims = list(dict.fromkeys(claims.claims))[:MAX_CLAIMS]
    errors = [e for i, c in enumerate(claims.claims) for e in _claim_errors(i, c, records)]
    if errors:
        raise WriterOutputError("; ".join(errors))
    return claims


def _metric(record: QueryRecord) -> str | None:
    return record.args.get("metric") or record.result.get("metric")


def order_key(record: QueryRecord) -> tuple[int, float]:
    """Concentrated breakdowns first, by concentration_pp; then everything else."""
    res = record.result
    if record.tool != "breakdown_change":
        return (1, 0.0)
    return (0 if res.get("concentrated") else 1, -(res.get("concentration_pp") or 0.0))


def _default_claims(record: QueryRecord) -> list[Claim]:
    types = allowed_types(record)
    if "breakdown" in types:
        return [Claim(type=t, q_id=record.query_id, n=3 if t == "breakdown" else None)
                for t in ("change", "breakdown") if t in types]
    for t in ("change", "level", "list"):
        if t in types:
            return [Claim(type=t, q_id=record.query_id, n=3 if t == "list" else None)]
    return []


def cover_every_metric(claims: Claims, records: list[QueryRecord]) -> Claims:
    """Add default claims for each fetched metric that no claim mentions."""
    by_id = {r.query_id: r for r in records}
    covered = {_metric(by_id[c.q_id]) for c in claims.claims if c.q_id in by_id}
    for record in sorted(records, key=order_key):  # stable for ties
        metric = _metric(record)
        if metric is None or metric in covered:
            continue
        defaults = _default_claims(record)
        if defaults:
            claims.claims.extend(defaults)
            covered.add(metric)
    return claims
