"""Tier 1 eval freshness gate (design rule C). Uses git commit times, never file times.

A CI checkout gives every file the same mtime, so mtimes mean nothing. This check
compares:
  * the git commit time of the newest committed evals/results/*.json
  * the git commit time of the newest commit touching app/planner, app/writer,
    app/tools, app/llm or catalogue/
The results must be at least as new as that code, must come from the real data
(db_label: olist), and their holdout metrics must meet evals/thresholds.yaml.

While thresholds.yaml says `enforce: false` (no real Tier 2 run yet), the check prints
a visible warning saying so and passes. It never fakes a result. CI must check out
with fetch-depth: 0, or git log cannot see the history.

    python -m scripts.check_freshness [repo_root]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

WATCHED = ["app/planner", "app/writer", "app/tools", "app/llm", "catalogue"]
THRESHOLDS = Path("evals/thresholds.yaml")
RESULTS_GLOB = "evals/results/*.json"


def commit_time(root: Path, *paths: str) -> int | None:
    """Unix time of the last commit touching any of `paths`, or None if never committed."""
    out = subprocess.run(["git", "log", "-1", "--format=%ct", "--", *paths], cwd=root,
                         capture_output=True, text=True, check=True).stdout.strip()
    return int(out) if out else None


def latest_results(root: Path) -> tuple[Path, int] | None:
    """The committed results file with the newest commit time."""
    best = None
    for path in sorted(root.glob(RESULTS_GLOB)):
        ct = commit_time(root, str(path.relative_to(root)))
        if ct is not None and (best is None or ct > best[1]):
            best = (path, ct)
    return best


def threshold_failures(metrics: dict, thresholds: dict) -> list[str]:
    failures = []
    for name, limit in (thresholds.get("max") or {}).items():
        value = metrics.get(name)
        if value is None or value > limit:
            failures.append(f"{name} = {value} (max {limit})")
    for name, limit in (thresholds.get("min") or {}).items():
        value = metrics.get(name)
        if value is None or value < limit:
            failures.append(f"{name} = {value} (min {limit})")
    return failures


def check(root: Path) -> tuple[bool, list[str]]:
    """(passed, messages)."""
    thresholds = yaml.safe_load((root / THRESHOLDS).read_text())
    code_ct = commit_time(root, *WATCHED)
    found = latest_results(root)
    problems = []
    if found is None:
        problems.append("no committed evals/results/*.json yet (see evals/results/PENDING.md)")
    else:
        path, results_ct = found
        data = json.loads(path.read_text())
        if code_ct is not None and results_ct < code_ct:
            problems.append(f"{path.name} (committed {results_ct}) is older than the last "
                            f"change to {', '.join(WATCHED)} (committed {code_ct}); "
                            "rerun `make evals` and commit the results")
        if data.get("db_label") != "olist":
            problems.append(f"{path.name} was run on db_label={data.get('db_label')!r}, "
                            "not the real data ('olist')")
        split = thresholds.get("split", "holdout")
        metrics = data.get("splits", {}).get(split, {})
        problems += [f"{split}: {f}" for f in threshold_failures(metrics, thresholds)]

    if not thresholds.get("enforce", False):
        msgs = ["::warning::Eval gate NOT enforced (enforce: false in evals/thresholds.yaml). "
                "No real Tier 2 run has been committed yet; see evals/results/PENDING.md."]
        return True, msgs + [f"would fail: {p}" for p in problems]
    if problems:
        return False, [f"::error::{p}" for p in problems]
    name = found[0].name if found else "none"
    return True, [f"eval results are fresh and meet thresholds ({name})"]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    passed, messages = check(Path(args[0]) if args else Path("."))
    print("\n".join(messages))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
