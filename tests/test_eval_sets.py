"""Shape of the eval sets (design rule D), and the holdout isolation rule."""

from __future__ import annotations

from pathlib import Path

from app.catalogue import load_catalogue
from evals.sets import load_holdout, load_tuning

ROOT = Path(__file__).resolve().parents[1]

# The 12 v1 questions, word for word from ai-kpi-analyst eval/scenarios.yaml.
V1_QUESTIONS = [
    "Why did revenue drop?", "Why did AOV rise?", "Why did revenue drop?",
    "Why did late deliveries rise?", "Why did review scores fall?",
    "Why did the freight ratio rise?", "Why did orders rise?", "What changed in payments?",
    "Why did cancellations rise?", "Why did AOV fall?",
    "Why did revenue drop and late deliveries rise?", "Why did revenue drop?",
]


def test_v1_questions_copied_word_for_word_in_tuning_split():
    v1 = [q for q in load_tuning() if q.source == "v1"]
    assert [q.question for q in v1] == V1_QUESTIONS
    assert all(q.split == "tuning" and q.month == "2018-05" for q in v1)
    assert not [q for q in load_holdout() if q.source == "v1"]


def test_sizes_and_mix():
    tuning, holdout = load_tuning(), load_holdout()
    every = tuning + holdout
    assert len(every) == 52
    assert len(holdout) == 22  # 10 original + 11 added 2026-12-14 + decoy h22
    assert sum(q.expect == "answer" for q in holdout) == 18
    assert sum(q.kind == "refuse" for q in every) == 10
    assert sum(q.kind == "adversarial" for q in every) == 5
    assert sum(q.source == "v2" for q in every) == 40
    assert sum(q.kind == "why" and q.source == "v2" for q in holdout) == 11


def test_ids_unique_and_months_are_strings():
    every = load_tuning() + load_holdout()
    assert len({q.id for q in every}) == len(every)
    assert all(isinstance(q.month, str) and len(q.month) == 7 for q in every)


def test_expected_metrics_exist_in_catalogue():
    names = set(load_catalogue().metrics)
    for q in load_tuning() + load_holdout():
        assert set(q.metrics) <= names, q.id
        if q.expected_call:
            assert q.expected_call.args["metric"] in names


def test_nothing_but_run_evals_reads_the_holdout_set():
    """Holdout must never feed prompt tuning: only the eval runner may load it."""
    allowed = {ROOT / "scripts/run_evals.py", ROOT / "evals/sets.py"}
    offenders = []
    for folder in ("app", "scripts", "evals"):
        for path in (ROOT / folder).rglob("*.py"):
            text = path.read_text()
            if path not in allowed and ("holdout.yaml" in text or "load_holdout" in text):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
