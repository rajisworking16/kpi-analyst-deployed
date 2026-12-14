"""Tier 2 eval run: every golden (tuning) and holdout question, against a real model.

    python -m scripts.run_evals                     # needs Ollama and data/olist.duckdb
    python -m scripts.run_evals --hardware-note "M2 Pro, 32 GB"
    python -m scripts.run_evals --split tuning --out /tmp/iter   # tuning only, to iterate

A tuning-only run has no holdout metrics, so the CI gate never accepts it.

HOLDOUT RULE: evals/holdout.yaml is read by this script only, to measure. It is never
used to tune prompts, the planner, the writer or the catalogue. Do not change a prompt
after reading holdout answers; if you do, the holdout numbers stop being held-out and
must be reported as tuning numbers. scripts/record_llm_outputs.py and every prompt
module read only the tuning set (tests/test_eval_sets.py checks this).

Writes evals/results/<UTC timestamp>.json with:
  git_sha (and whether the tree was dirty), model, provider, hardware note, timestamp,
  database label, per-split metrics (holdout first: it is the headline), the
  "v1 questions (tuning set)" comparison, and every question's row with its answer.
Prints a markdown summary to paste into the README. Numbers come only from this script.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import Settings
from app.llm import make_llm
from evals.runner import run_question
from evals.scoring import aggregate
from evals.sets import load_holdout, load_tuning

RESULTS_DIR = Path("evals/results")


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def hardware_note(extra: str) -> str:
    cpu = _run(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.processor()
    mem = _run(["sysctl", "-n", "hw.memsize"])
    mem_gb = f"{int(mem) / 2**30:.0f} GB RAM" if mem.isdigit() else ""
    parts = [platform.platform(), platform.machine(), cpu, mem_gb, extra]
    return ", ".join(p for p in parts if p)


def v1_comparison(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The v1 questions only: rule A (v2) vs the v1 method, same answers."""
    agg = aggregate([r for r in rows if r["source"] == "v1"])
    return {
        "label": "v1 questions (tuning set)",
        "n_questions": agg["n_questions"],
        "unsupported_number_rate_rule_a": agg["unsupported_number_rate"],
        "unsupported_number_rate_v1_method": agg["v1_method_unsupported_number_rate"],
        "top1_accuracy": agg["top1_accuracy"],
        "top3_accuracy": agg["top3_accuracy"],
    }


def _fmt(x: Any) -> str:
    if x is None:
        return "n/a"
    return f"{x:.3f}" if isinstance(x, float) else str(x)


def markdown_summary(result: dict[str, Any]) -> str:
    keys = ["n_questions", "unsupported_number_rate", "citation_coverage",
            "correct_refusal_rate", "false_refusal_rate", "writer_failure_rate",
            "adversarial_pass_rate",
            "top1_accuracy", "top3_accuracy", "tool_selection_accuracy", "value_accuracy",
            "latency_p50_s", "latency_p95_s"]
    s = result["splits"]
    lines = ["| Metric | Holdout (headline) | Tuning |", "|---|---|---|"]
    lines += [f"| {k} | {_fmt(s['holdout'][k])} | {_fmt(s['tuning'][k])} |" for k in keys]
    v1 = result["v1_comparison"]
    lines += ["", f"**{v1['label']}**", "", "| Metric | v2 (rule A) | v1 method |",
              "|---|---|---|",
              f"| unsupported_number_rate | {_fmt(v1['unsupported_number_rate_rule_a'])} | "
              f"{_fmt(v1['unsupported_number_rate_v1_method'])} |",
              f"| top1 / top3 accuracy | {_fmt(v1['top1_accuracy'])} / "
              f"{_fmt(v1['top3_accuracy'])} | same scorer |"]
    lines += ["", f"Model {result['model']}, {result['hardware']}, git {result['git_sha'][:7]}, "
              f"{result['timestamp']}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=None, help="default: DUCKDB_PATH")
    parser.add_argument("--db-label", default="olist",
                        help="what the database is; the CI gate only accepts 'olist'")
    parser.add_argument("--hardware-note", default="")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    parser.add_argument("--limit", type=int, default=None, help="first N per split (smoke)")
    parser.add_argument("--split", choices=["both", "tuning", "holdout"], default="both")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    db = args.db or settings.duckdb_path
    if not db.exists():
        print(f"No database at {db}. See evals/results/PENDING.md.", file=sys.stderr)
        return 2
    llm = make_llm(settings)

    questions = []
    if args.split in ("both", "holdout"):
        questions += load_holdout()[: args.limit]
    if args.split in ("both", "tuning"):
        questions += load_tuning()[: args.limit]
    rows = []
    with tempfile.TemporaryDirectory() as workdir:
        for i, q in enumerate(questions, 1):
            row = run_question(q, db, llm, Path(workdir))
            rows.append(row)
            status = "ERROR" if row.get("error") else ("ok" if row["correct"] else "miss")
            print(f"[{i}/{len(questions)}] {q.split:7} {q.id}: {status}", flush=True)

    now = datetime.now(UTC)
    result = {
        "git_sha": _run(["git", "rev-parse", "HEAD"]),
        "git_dirty": bool(_run(["git", "status", "--porcelain"])),
        "model": llm.model,
        "provider": getattr(llm, "provider", "unknown"),
        "hardware": hardware_note(args.hardware_note),
        "timestamp": now.isoformat(timespec="seconds"),
        "db_label": args.db_label,
        "splits_run": args.split,
        "splits": {
            "holdout": aggregate([r for r in rows if r["split"] == "holdout"]),
            "tuning": aggregate([r for r in rows if r["split"] == "tuning"]),
        },
        "v1_comparison": v1_comparison([r for r in rows if r["split"] == "tuning"]),
        "questions": rows,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{now.strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(result, indent=1, default=str))
    print(f"\nWrote {path}\n\n{markdown_summary(result)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
