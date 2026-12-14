"""Writer: tool results -> draft text with [q:<id>] markers. Refusals need no LLM.

    model -> claims JSON --parse_claims--> valid? --render_claims--> draft
                                 | no
                                 v
              one retry, told what was wrong --> valid? --> draft
                                                   | no
                                                   v
                         COULDNT_PHRASE (fixed text), failed=True

The model only picks claims from a fixed menu (app/writer/claims.py); code adds a
default claim for any fetched metric the model left out; every sentence
and number is written by app/writer/render.py from stored results. A failed writer is
counted as a failure in the evals (evals/scoring.py), not passed off as an answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.catalogue import Catalogue
from app.llm.client import LLM
from app.planner.schema import Refusal
from app.tools.records import QueryRecord
from app.writer.claims import WriterOutputError, cover_every_metric, parse_claims
from app.writer.prompt import build_retry_prompt, build_writer_prompt
from app.writer.render import render_claims

COULDNT_PHRASE = ("I found the figures for this question but couldn't phrase an answer "
                  "from them reliably, so I'm not showing one. A reviewer can see the "
                  "query results under Sources.")


@dataclass
class WriterResult:
    draft: str
    raw: list[str] = field(default_factory=list)  # every model output, in order
    latency_s: float = 0.0
    failed: bool = False
    errors: list[str] = field(default_factory=list)  # why each rejected output failed


def write(llm: LLM, question: str, records: list[QueryRecord], retries: int = 1
          ) -> WriterResult:
    by_id = {r.query_id: r for r in records}
    result = WriterResult(draft="")
    system, user = build_writer_prompt(question, records)
    for attempt in range(retries + 1):
        if attempt:
            system, user = build_retry_prompt(question, records, result.raw[-1],
                                              result.errors[-1])
        r = llm.complete(system, user, json_mode=True)
        result.raw.append(r.text)
        result.latency_s += r.latency_s
        try:
            claims = parse_claims(r.text, by_id)
        except WriterOutputError as e:
            result.errors.append(str(e))
            continue
        result.draft = render_claims(cover_every_metric(claims, records), by_id)
        return result
    result.draft, result.failed = COULDNT_PHRASE, True
    return result


def refusal_text(refusal: Refusal, catalogue: Catalogue) -> str:
    """Fixed wording per refusal category. Contains no numbers, so it always passes
    the citation checker. The model's own reason is kept on the Answer for reviewers,
    not shown here, because it is free text that could contain uncited numbers.
    """
    metrics = ", ".join(m.label.lower() for m in catalogue.metrics.values())
    if refusal.category == "unsafe":
        return ("I can't help with that. I only answer questions from the approved metric "
                "catalogue, and I never write SQL, change data or share personal data.")
    if refusal.category in ("parse_error", "tool_error"):
        return ("I couldn't turn that question into a valid query against the metric "
                "catalogue, so I won't guess. Try naming a metric and a month. "
                f"Available metrics: {metrics}.")
    if refusal.category == "unclear":
        return ("I'm not sure what you're asking. Try naming a metric and a month. "
                f"Available metrics: {metrics}.")
    return ("I can't answer that from the approved metric catalogue. "
            f"Available metrics: {metrics}.")
