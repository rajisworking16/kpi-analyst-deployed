# Finishing log (phases 0-4)

Evidence for each phase of the finishing pass. Every metric here is copied from a
report file in `evals/results/` (file named next to it) or from a command's output
quoted below. Anything not measured says "not measured".

## Phase 0: baseline (before any code change, git 6fca240)

### Checks
| Check | Command | Result |
|---|---|---|
| Lint (Python) | `ruff check .` (in `make test`) | pass ("All checks passed!") |
| Tests (Python) | `pytest -q` (in `make test`) | pass, 290 passed |
| Tests (web) | `vitest run` (in `make test`) | pass, 5 passed |
| Type check (web) | `tsc --noEmit` (in `make test`) | pass |
| Type check (Python) | none configured | not measured: no Python type checker in the repo |
| Coverage | none configured | not measured: pytest-cov not installed, no coverage step |
| Eval gate | `python -m scripts.check_freshness` | pass: "eval results are fresh and meet thresholds (20261214T194959Z.json)" |
| Web build | `npm run build` in `web/` | pass |
| CI secret scan | none configured | not present in `.github/workflows/ci.yml` |

### Eval metrics (holdout split)
The finishing brief expected the baseline top3_accuracy ≈ 0.40, citation_coverage ≈ 0.78
and unsupported_number_rate ≈ 0.26. Those values match the **first** committed report.
The latest committed report, and a fresh holdout run on the unchanged code, already
meet every threshold.

| Metric | `20261214T042202Z.json` (first run, old writer) | `20261214T194959Z.json` (latest committed) | `20261214T211359Z.json` (Phase 0 run, holdout only) | Threshold |
|---|---|---|---|---|
| top3_accuracy | 0.4 | 1.0 | 1.0 | min 0.60 |
| citation_coverage | 0.782608695652174 | 1.0 | 1.0 | min 0.95 |
| unsupported_number_rate | 0.2608695652173913 | 0.0 | 0.0 | max 0.05 |

Latency in the Phase 0 run (p50 23.387 s, p95 64.087 s) is not comparable with
earlier runs: `make test` ran on the same machine at the same time.

### Spec audit (Phase 3 list) at baseline
| Spec item | State at baseline | Evidence |
|---|---|---|
| Typed tools only | exists | `app/tools/`, `app/planner/schema.py`; `tests/test_pipeline.py::test_sql_in_plan_never_reaches_the_database`, `tests/test_planner.py` |
| Every number cited | exists in the pipeline, the approval gate and the eval path; the API test only checks a marker is present | `app/writer/render.py`, `app/citations/`; `tests/test_writer.py::test_every_claim_type_on_real_results_passes_the_checker`, `tests/test_api.py` |
| Refusals | exists | `app/planner/`, `app/writer/writer.py::refusal_text`; `tests/test_planner.py`, `tests/test_pipeline.py::test_refusal_uses_fixed_text_and_no_writer_call` |
| Human approval | exists for publishing answers; the data path is read-only, but the README doesn't say so | `app/approvals/`; `tests/test_approvals.py`, `tests/test_api.py` |
| Eval harness as CI gate | exists: CI checks the committed holdout report against `evals/thresholds.yaml` (it doesn't run the model in CI: CI never sees real data, design rule B) | `.github/workflows/ci.yml`, `scripts/check_freshness.py`, `tests/test_freshness.py` |
| MCP server | exists, with in-process tests that list tools and call one; **missing**: README section on connecting a client, and a scripted check over the real stdio transport | `app/mcp_server/`, `tests/test_mcp.py` |
| Stakeholder UI | UI exists and builds; **missing**: a stakeholder can't ask a question (`/api/ask` allows analyst and reviewer only; the stakeholder UI shows approved answers only) | `web/`, `app/api/routes.py` |
| Hardening notes | **missing** (no FIELD_NOTES.md) | none |
