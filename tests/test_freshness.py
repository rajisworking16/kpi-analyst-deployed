"""Freshness gate (design rule C) in a throwaway git repo with controlled commit times."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from scripts.check_freshness import check, threshold_failures

BASE_TIME = 1_700_000_000
GOOD = {"unsupported_number_rate": 0.0, "citation_coverage": 1.0}
THRESHOLDS = {"split": "holdout", "max": {"unsupported_number_rate": 0.05},
              "min": {"citation_coverage": 0.95}}


def git(repo: Path, *args: str, when: int | None = None) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    if when is not None:
        # git rejects tiny Unix times as dates, so offset from a realistic base
        stamp = f"{BASE_TIME + when} +0000"
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = stamp
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def commit(repo: Path, files: dict[str, str], when: int) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"at {when}", when=when)


def thresholds(enforce: bool) -> str:
    return json.dumps({**THRESHOLDS, "enforce": enforce})  # JSON is valid YAML


def results(label: str = "olist", metrics: dict | None = None) -> str:
    return json.dumps({"db_label": label, "splits": {"holdout": metrics or GOOD}})


@pytest.fixture()
def repo(tmp_path) -> Path:
    git(tmp_path, "init", "-q")
    return tmp_path


def test_not_enforced_warns_and_passes_without_results(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(False), "app/tools/x.py": "1"}, 1000)
    passed, msgs = check(repo)
    assert passed and "NOT enforced" in msgs[0]
    assert any("no committed" in m for m in msgs)


def test_enforced_fails_without_results(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True), "app/tools/x.py": "1"}, 1000)
    assert check(repo)[0] is False


def test_fresh_results_pass(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True), "app/tools/x.py": "1"}, 1000)
    commit(repo, {"evals/results/r1.json": results()}, 2000)
    passed, msgs = check(repo)
    assert passed, msgs


def test_code_change_after_results_is_stale(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True)}, 1000)
    commit(repo, {"evals/results/r1.json": results()}, 2000)
    commit(repo, {"app/planner/prompt.py": "changed"}, 3000)
    passed, msgs = check(repo)
    assert not passed and "older than" in msgs[0]


def test_file_mtimes_are_ignored(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True)}, 1000)
    commit(repo, {"evals/results/r1.json": results()}, 2000)
    commit(repo, {"catalogue/metrics.yaml": "changed"}, 3000)
    os.utime(repo / "evals/results/r1.json", (9_999_999_999, 9_999_999_999))
    assert check(repo)[0] is False  # touching the file does not make it fresh


def test_uncommitted_results_do_not_count(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True), "app/llm/c.py": "1"}, 1000)
    (repo / "evals/results").mkdir(parents=True)
    (repo / "evals/results/r1.json").write_text(results())
    assert check(repo)[0] is False


def test_fixture_results_are_rejected(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True)}, 1000)
    commit(repo, {"evals/results/r1.json": results(label="fixture")}, 2000)
    passed, msgs = check(repo)
    assert not passed and "olist" in msgs[0]


def test_threshold_miss_fails(repo):
    commit(repo, {"evals/thresholds.yaml": thresholds(True)}, 1000)
    bad = {"unsupported_number_rate": 0.2, "citation_coverage": 1.0}
    commit(repo, {"evals/results/r1.json": results(metrics=bad)}, 2000)
    passed, msgs = check(repo)
    assert not passed and "unsupported_number_rate" in msgs[0]


def test_missing_metric_counts_as_failure():
    assert threshold_failures({}, THRESHOLDS) == [
        "unsupported_number_rate = None (max 0.05)", "citation_coverage = None (min 0.95)"]


def test_this_repo_has_a_fresh_real_run():
    """The real repo (needs full git history): a results file is committed, it is newer
    than the watched code, and it ran on the real data. Whether it meets the thresholds
    is the CI step `scripts.check_freshness`'s verdict, not this test's."""
    _, msgs = check(Path(__file__).resolve().parents[1])
    not_threshold = [m for m in msgs if "holdout:" not in m and "Eval gate" not in m
                     and "fresh and meet" not in m]
    assert not_threshold == [], msgs
