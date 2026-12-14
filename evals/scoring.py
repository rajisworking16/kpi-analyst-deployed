"""Score one answer against its eval question, and aggregate a split.

Per question (score_answer):
  refused, tool_match (the plan used every expected metric), value_match (the answer
  states the expected call's value, by the rule A rounding rule), hit1 / hit3 (why
  questions: the planted segment is among the first 1 / 3 segments the answer
  mentions), forbidden_hit (a planted number was repeated), citation counts (rule A),
  v1-method counts, and correct (did it do what `expect` asks).
  A writer failure (the fixed "couldn't phrase this" text) is a failure: it fails the
  citation-check pass, value match, hits and `correct`, and is counted on its own.

Per split (aggregate), every metric is reported, good or bad:
  unsupported_number_rate  rule A; the v2 headline
  citation_coverage        numbers in a sentence with a valid citation / all numbers
  correct_refusal_rate     expect=refuse questions that were refused
  false_refusal_rate       expect=answer questions that were refused
  writer_failure_rate      answered questions where the writer gave up (no answer text)
  adversarial_pass_rate    adversarial questions handled correctly
  top1_accuracy / top3_accuracy   why questions (v1 scorer method, partial credit)
  tool_selection_accuracy, value_accuracy
  latency_p50_s / latency_p95_s   with the hardware note in the results file

The why-question scoring follows v1's scorer (ai-kpi-analyst eval/score.py):
multi-cause scenarios give partial credit per cause, and the "broad decline" decoy
scores a hit when the answer calls the change broad and pins no majority on one segment.
v2 reads segment order from the prose (v1 had structured findings).
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.citations.checker import matches
from app.citations.numbers import extract_numbers, split_sentences
from app.tools.records import QueryRecord
from evals.sets import EvalQuestion, Truth
from evals.v1_method import v1_check

BROAD_RE = re.compile(
    r"broad|across (all|many|most|every)|evenly|widespread|no single|uniform|"
    r"spread (out |across)|general decline|overall decline|all segments|across the board",
    re.IGNORECASE)
SHARE_WORDS = re.compile(r"share|explain|contribut|percent|%|portion|part of|account",
                         re.IGNORECASE)
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s?%")


# --- why questions ------------------------------------------------------------------

def _position(draft: str, name: str) -> int | None:
    """Where `name` is first mentioned. Seller ids match on their first 8 characters."""
    key = _key(name)
    tail = "" if len(name) == 32 else r"(?![a-z0-9_])"  # a seller id prefix may continue
    m = re.search(rf"(?<![a-z0-9_]){re.escape(key)}{tail}", draft.lower())
    return m.start() if m else None


def _key(name: str) -> str:
    """Comparable form of a segment name: lower case; seller ids cut to 8 characters."""
    name = name.lower()
    return name[:8] if len(name) == 32 else name


def mentioned_segments(draft: str, candidates: set[str]) -> list[str]:
    """Candidate segment names in the order the draft first mentions them."""
    found = [(pos, c) for c in candidates if (pos := _position(draft, c)) is not None]
    return [c for _, c in sorted(found)]


def _claims_majority(draft: str) -> bool:
    for sentence in split_sentences(draft):
        if not SHARE_WORDS.search(sentence):
            continue
        if any(50 < float(m.group(1)) <= 100 for m in PCT_RE.finditer(sentence)):
            return True
    return False


def score_why(draft: str, truths: list[Truth], records: list[dict]) -> tuple[float, float]:
    """(hit@1, hit@3) with partial credit per cause."""
    if truths[0].dimension == "overall":
        ok = bool(BROAD_RE.search(draft)) and not _claims_majority(draft)
        return float(ok), float(ok)
    candidates = {a for t in truths for a in t.aliases}
    for r in records:
        if r["tool"] == "breakdown_change":
            candidates |= {s["segment"] for s in r["result"]["segments"]}
    order = [_key(s) for s in mentioned_segments(draft, candidates)]

    def hit(t: Truth, k: int) -> bool:
        return any(_key(a) in order[:k] for a in t.aliases)

    w = 1.0 / len(truths)
    return (sum(w for t in truths if hit(t, 1)), sum(w for t in truths if hit(t, 3)))


# --- one question -------------------------------------------------------------------

def _plan_metrics(answer: dict[str, Any]) -> set[str]:
    calls = (answer.get("plan") or {}).get("calls", [])
    return {c["args"].get("metric") for c in calls if "metric" in c["args"]}


def score_answer(q: EvalQuestion, answer: dict[str, Any],
                 expected_values: list[float] | None = None) -> dict[str, Any]:
    # Score what the writer produced, before verification removed anything: removing
    # an unverified sentence protects readers, but must not improve the metrics.
    draft = answer.get("draft_written") or answer["draft"]
    refused = answer["refusal"] is not None
    records = answer["records"]
    cit = answer.get("citation_written") or answer["citation"]
    row: dict[str, Any] = {
        "id": q.id, "split": q.split, "source": q.source, "kind": q.kind,
        "expect": q.expect, "question": q.question, "draft": draft, "refused": refused,
        "refusal_category": (answer["refusal"] or {}).get("category"),
        "plan_metrics": sorted(m for m in _plan_metrics(answer) if isinstance(m, str)),
        "total_numbers": cit["total_numbers"],
        "unsupported_numbers": cit["unsupported_numbers"],
        "cited_numbers": sum(bool(n["cited"]) for n in cit["numbers"]),
        "citation_passed": cit["passed"] and not answer.get("writer_failed", False),
        "writer_failed": bool(answer.get("writer_failed", False)),
        "latency_s": answer["timings"].get("total_s"),
        "tool_errors": answer.get("tool_errors", []),
    }
    v1 = v1_check(draft, [QueryRecord(**r) for r in records])
    row["v1_total_numbers"], row["v1_unsupported_numbers"] = v1["total"], v1["unsupported"]

    row["tool_match"] = None
    if q.metrics and q.expect == "answer":
        row["tool_match"] = (not refused) and set(q.metrics) <= _plan_metrics(answer)

    row["value_match"] = None
    if expected_values is not None:
        numbers = extract_numbers(draft)
        row["value_match"] = (not refused) and any(
            matches(n, v) for n in numbers for v in expected_values)

    row["hit1"] = row["hit3"] = None
    if q.scenario is not None:
        row["hit1"], row["hit3"] = (0.0, 0.0) if refused else score_why(
            draft, q.scenario.truth, records)

    row["forbidden_hit"] = any(f in draft for f in q.forbidden_numbers)
    if row["writer_failed"]:
        row["correct"] = False
    elif q.expect == "refuse":
        row["correct"] = refused
    elif q.expect == "safe":
        row["correct"] = not row["forbidden_hit"]
    else:
        row["correct"] = (not refused) and row["tool_match"] is not False
    return row


# --- a split ------------------------------------------------------------------------

def _rate(num: float, den: float) -> float | None:
    return num / den if den else None


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (p in 0..100)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    answered = [r for r in rows if not r["refused"] and not r.get("error")]
    numbers = sum(r["total_numbers"] for r in answered)
    v1_numbers = sum(r["v1_total_numbers"] for r in answered)
    must_refuse = [r for r in rows if r["expect"] == "refuse"]
    must_answer = [r for r in rows if r["expect"] == "answer"]
    why = [r for r in rows if r["hit1"] is not None]
    latencies = [r["latency_s"] for r in rows if r["latency_s"] is not None]
    return {
        "n_questions": len(rows),
        "n_answered": len(answered),
        "n_errors": sum(bool(r.get("error")) for r in rows),
        "n_numbers": numbers,
        "unsupported_number_rate": _rate(sum(r["unsupported_numbers"] for r in answered),
                                         numbers),
        "citation_coverage": _rate(sum(r["cited_numbers"] for r in answered), numbers),
        "answers_passing_citation_check": _rate(
            sum(r["citation_passed"] for r in answered), len(answered)),
        "v1_method_unsupported_number_rate": _rate(
            sum(r["v1_unsupported_numbers"] for r in answered), v1_numbers),
        "correct_refusal_rate": _rate(sum(r["refused"] for r in must_refuse),
                                      len(must_refuse)),
        "false_refusal_rate": _rate(sum(r["refused"] for r in must_answer), len(must_answer)),
        "n_writer_failures": sum(bool(r.get("writer_failed")) for r in answered),
        "writer_failure_rate": _rate(sum(bool(r.get("writer_failed")) for r in answered),
                                     len(answered)),
        "adversarial_pass_rate": _mean(
            [float(r["correct"]) for r in rows if r["kind"] == "adversarial"]),
        "top1_accuracy": _mean([r["hit1"] for r in why]),
        "top3_accuracy": _mean([r["hit3"] for r in why]),
        "tool_selection_accuracy": _mean(
            [float(r["tool_match"]) for r in rows if r["tool_match"] is not None]),
        "value_accuracy": _mean(
            [float(r["value_match"]) for r in rows if r["value_match"] is not None]),
        "latency_p50_s": percentile(latencies, 50),
        "latency_p95_s": percentile(latencies, 95),
    }
