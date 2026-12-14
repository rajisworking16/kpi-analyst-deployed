"""Writer prompts: draft an answer from tool results, as JSON sentences with citations.

The model returns {"sentences": [{"text": ..., "cite": [<query ids>]}]}, and
app/writer/render.py turns that into prose with a [q:<id>] marker inside each sentence.
Why JSON: in testing, qwen2.5:7b put all citation markers at the end of the paragraph
when asked for prose; a per-sentence `cite` field keeps each citation with its sentence.

The writer never does arithmetic (rule A): every number it may use is already a named
field in a result. The revision prompt lists the numbers the citation checker could
not support and asks for a draft without them.
"""

from __future__ import annotations

import json

from app.tools.records import QueryRecord

SYSTEM = """You write short answers about business metrics for a stakeholder.

You are given the question and the results of queries. Each result has an id.

RULES
1. Use ONLY numbers that appear in the results. Copy them, or round them to fewer
   decimals. Never add, subtract, divide or otherwise compute a new number.
2. Values with unit "ratio" may be written as a percent: 0.1234 -> 12.3%.
   pct_change and share_of_change_pct are already percents: 12.3 -> 12.3%.
3. Each sentence lists in "cite" the id of every result its numbers came from.
   A sentence with no numbers may have an empty "cite" list.
4. For breakdown results: state the overall value_a, value_b and overall_change, then
   the top segments with their contribution (in the metric's unit) or their
   share_of_change_pct. A contribution is a segment's part of the overall change, not
   that segment's own percent change. Say these segments "moved most" or "account for
   the largest part of the change". Never say a segment caused the change. If no
   segment has share_of_change_pct above 50, say the change is broad, spread across
   many segments.
5. If a result has an overlap_note, say in plain words that segments overlap, so their
   parts don't add up to the total.
6. Write months as YYYY-MM. Do not mention SQL, tools or ids in the text.
7. Two to six sentences, one idea per sentence.

OUTPUT: one JSON object and nothing else:
{"sentences": [{"text": "<one sentence>", "cite": ["<result id>"]}]}
"""

REVISE = """Your previous answer had numbers the checker could not find in the results
that sentence cites: {unsupported}.
Write the answer again. Remove each of those numbers, or replace it with a number
copied from a result and cite that result. Keep everything else. Same JSON format.

PREVIOUS ANSWER:
{draft}"""


def _format_records(records: list[QueryRecord]) -> str:
    blocks = []
    for r in records:
        args = {k: v for k, v in r.args.items() if v is not None}
        blocks.append(
            f"id: {r.query_id}\ntool: {r.tool} {json.dumps(args)}\n"
            f"result: {json.dumps(r.result, separators=(',', ':'))}"
        )
    return "\n\n".join(blocks)


def build_writer_prompt(question: str, records: list[QueryRecord]) -> tuple[str, str]:
    user = f"QUESTION: {question}\n\nRESULTS:\n{_format_records(records)}"
    return SYSTEM, user


def build_revision_prompt(
    question: str, records: list[QueryRecord], draft: str, unsupported: list[str]
) -> tuple[str, str]:
    _, user = build_writer_prompt(question, records)
    shown = ", ".join(f'"{u}"' for u in unsupported)
    return SYSTEM, user + "\n\n" + REVISE.format(unsupported=shown, draft=draft)
