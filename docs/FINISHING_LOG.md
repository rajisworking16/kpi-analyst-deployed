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

## Phase 1: grounding

### Failure categories (latest report before the change: `20261214T211359Z.json`, holdout, 22 questions)
| Category | Count |
|---|---|
| (a) number stated, but the cited result doesn't hold it | 0 |
| (b) number stated with no citation | 0 |
| (c) wrong KPI selected (`tool_match` false) | 0 |
| (d) other (incorrect, or an error) | 0 |

### Mechanism added (commit 23c2b1d)
- Numbers already come only from tool results. The writer picks claims from a menu,
  and `app/writer/render.py` writes every sentence from stored values with a
  `[q:<id>]` marker (`tests/test_writer.py::test_every_claim_type_on_real_results_passes_the_checker`).
- New post-generation verification, `app/citations/verify.py`:
  - **Removal:** after the checker runs, every sentence with a number that doesn't
    match its cited result, or with a citation of an unknown query, is removed from
    the shown answer.
  - **Flagging:** removed sentences are kept for reviewers and shown in the Review UI.
  - **Nothing left:** if nothing verifiable remains, the answer says "I couldn't
    verify any figure..." instead of stating a number.
  - **Tests:** `tests/test_verify.py`, `web/src/screens/Review.test.tsx`.
- Evals score the draft before removal (`draft_written`, `citation_written` in
  `evals/scoring.py`), so verification can't improve the metrics.
  `tests/test_verify.py::test_pipeline_removes_but_evals_still_count_the_slip`
  checks this.
- Unanswerable from sourced values:
  - **No query result:** `tool_error` refusal text (`app/writer/writer.py::refusal_text`).
  - **Writer gave up:** fixed `COULDNT_PHRASE` text.
  - **All figures removed:** `NOTHING_VERIFIED`.

### Exit check (`20261214T212239Z.json`, holdout, git 23c2b1d, clean tree)
| Metric | Value | Threshold | Met |
|---|---|---|---|
| citation_coverage | 1.0 | min 0.95 | yes |
| unsupported_number_rate | 0.0 | max 0.05 | yes |
| sentences removed by verification | 0 | none | |

## Phase 2: KPI selection

### Category (c) failures to work from
None. `tool_match` is false for 0 questions in every report: `20261214T194959Z.json`
(tuning 30, holdout 22), `20261214T211359Z.json` and `20261214T212239Z.json`
(holdout 22). `tool_selection_accuracy` is 1.0 in each. So this phase could only
make KPI selection more general and check that nothing regressed; it could not fix
a measured failure.

### Mechanism added
- **Business synonyms in the catalogue** (commit 635f819). Each metric and dimension
  in `catalogue/metrics.yaml` has an `also_called` list (e.g. revenue: sales,
  turnover; aov: basket size, average ticket). The planner prompt renders them next
  to each definition and unit, replacing the six hard-coded pairs in the old rule 5.
  A new metric's synonyms now reach the planner without a prompt edit.
- **Unambiguous synonyms.** The catalogue validator (`app/catalogue/models.py`)
  rejects a synonym that names two metrics or two dimensions, or another one's name
  (`tests/test_catalogue.py`).
- **Grain.** The catalogue declares `grain: month` (validated as the only allowed
  value). The planner is told to refuse weekly, daily or custom-range questions as
  out of catalogue, not approximate them (`tests/test_planner.py::test_prompt_renders_catalogue_synonyms_and_grain`).
- **Regression the change caused, and its fix** (commits 1f377ac, 896a031). With the
  new prompt, the planner fetched all five revenue breakdowns for a two-metric
  question, and the writer then left the second metric out. Tuning top-3 fell from
  0.833 to 0.792. Fix: `cover_every_metric` in `app/writer/claims.py` adds default
  claims (change, plus the most concentrated breakdown) for any fetched metric the
  model left out (`tests/test_writer.py`). Logged in AI_WORKFLOW.md.

### Tuning checks (not headline numbers; reports in `docs/runs/`)
| Report | git | top1 | top3 | tool selection | coverage | unsupported | writer failures |
|---|---|---|---|---|---|---|---|
| `evals/results/20261214T194959Z.json` (before) | 37f90a7 | 0.792 | 0.833 | 1.0 | 1.0 | 0.0 | 0.0 |
| `docs/runs/phase2_tuning_635f819.json` | 635f819 | 0.792 | 0.792 | 1.0 | 1.0 | 0.0 | 0.0 |
| `docs/runs/phase2_tuning_1f377ac.json` | 1f377ac | 0.792 | 0.792 | 1.0 | 1.0 | 0.0 | 0.0 |
| `docs/runs/phase2_tuning_896a031.json` | 896a031 | 0.792 | 0.833 | 1.0 | 1.0 | 0.0 | 0.0 |

### Exit check (`20261214T215907Z.json`, holdout 22, git 896a031, clean tree)
| Metric | Value | Threshold | Met |
|---|---|---|---|
| top3_accuracy | 1.0 | min 0.60 | yes |
| tool_selection_accuracy | 1.0 | none | |
| citation_coverage | 1.0 | min 0.95 | yes |
| unsupported_number_rate | 0.0 | max 0.05 | yes |

Holdout top-3 was already 1.0 before this phase (`20261214T212239Z.json`), so the
phase shows no regression, not an improvement.

## Phase 3: locked spec

| Item | Existed / built now | Code | Test or check |
|---|---|---|---|
| Typed tools only | existed | `app/tools/`, `catalogue/metrics.yaml`, `app/planner/schema.py` | `tests/test_tools.py`, `tests/test_catalogue.py`, `tests/test_planner.py` |
| Every number cited (pipeline) | existed | `app/writer/render.py`, `app/citations/`, `app/citations/verify.py` | `tests/test_writer.py::test_every_claim_type_on_real_results_passes_the_checker`, `tests/test_verify.py` |
| Every number cited (API payloads the UI renders) | built now | `app/api/routes.py` | `tests/test_api.py::test_every_number_in_api_answers_traces_to_its_cited_sources` |
| Every number cited (UI shows markers and sources) | existed; stakeholder view built now | `web/src/components/AnswerText.tsx`, `Sources.tsx`, `web/src/screens/MyQuestions.tsx` | `web/src/screens/Review.test.tsx`, `web/src/screens/MyQuestions.test.tsx` |
| Refusals | existed; stakeholder path built now | `app/writer/writer.py::refusal_text` | `tests/test_planner.py`, `tests/test_api.py::test_stakeholder_sees_a_refusal_at_once_and_it_has_no_numbers`, adversarial and out-of-catalogue eval questions |
| Human approval | existed | `app/approvals/` | `tests/test_approvals.py`, `tests/test_api.py` |
| Read-only, stated | built now (statement; no write path existed to remove) | README "Read-only"; `app/db/connect.py::connect_read_only` | the only writes are approvals and audit rows |
| Eval harness as CI gate | existed, verified wired | `.github/workflows/ci.yml` (last step `scripts.check_freshness`; replay inside pytest) | `tests/test_freshness.py`, `tests/test_replay.py` |
| MCP server, README connection section, scripted check | server existed; README section, `scripts/mcp_smoke.py` and stdio test built now | `app/mcp_server/`, `scripts/mcp_smoke.py` | `tests/test_mcp.py`, `tests/test_mcp_stdio.py` |
| Stakeholder UI: ask, see answer with citations, see refusals | built now (asking; approval kept in front of answers) | `app/api/routes.py` (`/api/ask` for every role, `/api/my/questions`), `web/src/screens/MyQuestions.tsx` | `tests/test_api.py` (3 stakeholder tests), `web/src/screens/MyQuestions.test.tsx`; `npm run build` passes |
| Documented way to run UI against backend | updated now | README Quickstart (`make dev`, Vite proxies `/api` to :8000) | Phase 4 clean-clone check |
| FIELD_NOTES.md (v2 hardening notes) | built now | `FIELD_NOTES.md` | notes only, nothing claimed as built |

Checks at the end of Phase 3: `make test` (307 pytest, ruff clean, 9 Vitest, tsc,
freshness passes on `20261214T215907Z.json`); `npm run build` passes.

## Phase 4: CI, clean clone, honesty pass

### CI (`.github/workflows/ci.yml`, mirrored in `make test`)
| Check | Before | Now |
|---|---|---|
| Lint | ruff | ruff |
| Types | tsc only (Python not measured) | tsc + mypy (`[tool.mypy]` in pyproject.toml); 14 mypy errors fixed with annotations and asserts, no behaviour change |
| Tests | pytest, Vitest | pytest, Vitest |
| Coverage | not measured | pytest-cov, floor 85% (set below the first measured total, 90.51%, not tuned to it) |
| Golden replay | `tests/test_replay.py` in pytest | unchanged |
| Secret scan | none | `scripts/check_secrets.py --history`: data/.env/database files, key patterns in tracked files and every committed line |
| UI build | not in CI | `npm run build` |
| Eval gate | `scripts.check_freshness`, last step | unchanged |

`evals/thresholds.yaml`: 0 diff lines since b6dac4b, the commit that set `enforce: true`.

### Final eval reports
- Holdout: `evals/results/20261214T221322Z.json` (git a6e33d7, clean): citation
  coverage 1.0, unsupported-number rate 0.0, top-3 1.0, every threshold met.
- Tuning: `docs/runs/final_tuning_5f5bd8b.json` (same code; 5f5bd8b only adds the
  holdout report): top-1 0.792, top-3 0.833.

### Clean-clone check (README only, clone of 0efe9d4 into a temp dir)
| Step (from README) | Result |
|---|---|
| `make setup` | passed |
| `make test` | passed: 310 pytest, coverage 90.51%, ruff, mypy, secret scan, 9 Vitest, tsc, UI build, freshness |
| `cp .env.example .env`; CSVs into `data/raw/`; `make data` | passed (CSVs copied from the local download instead of Kaggle) |
| `make dev` | API on :8000 and web on :5173 started |
| Stakeholder asks "What was revenue in 2018-05?" through the web proxy | pending, no answer shown; after reviewer approval: "Revenue in 2018-05 was R$ 977,544.69 [q:6010260f]." with source `6010260f` |
| Stakeholder asks "What was our profit margin last month?" | refused at once with the fixed out-of-catalogue text, no numbers |
| `cd web && npm run build` | passed |
| `.venv/bin/python -m scripts.mcp_smoke` | listed 5 tools, `get_metric` returned a value with `[q:6010260f]` |

Fixed after the check: `scripts/get_data.md` listed `olist_geolocation_dataset.csv`
as required, but `make data` doesn't use it. It now says the file can be left out.
