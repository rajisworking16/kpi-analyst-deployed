# kpi-analyst-deployed

[![ci](https://github.com/rajisworking16/kpi-analyst-deployed/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rajisworking16/kpi-analyst-deployed/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)
![Local LLM: Ollama](https://img.shields.io/badge/LLM-Ollama%20(local)-black.svg)

A governed metric-answering agent: a local LLM picks typed tools from a metric
catalogue, code computes and writes every number, each number is cited to a stored
query, and a human approves an answer before stakeholders see it.

**Status:** Built, awaiting live run. Not used by any team yet. Eval numbers below are
measured on the public Olist data with a local model (see [Evals](#evals)).

**Contents:** [What it does](#what-it-does) · [Why it's built this way](#why-its-built-this-way) ·
[Quickstart](#quickstart-clean-clone) · [Evals](#evals) · [Limitations](#limitations) ·
[Data license](#data-license) · [AI workflow](#ai-workflow)

## What it does
Ask a business question about the e-commerce metrics ("Why did revenue drop?", "What was
the late delivery rate in 2018-04?") and get a short written answer in which every number
is cited to a stored query, like `Revenue in 2018-05 was R$ <value> [q:3fa9c2d1].`

```mermaid
flowchart LR
    Q[Question] --> P["Planner (LLM)<br/>picks a tool call or refuses"]
    P -->|refusal| R[Fixed refusal text]
    P -->|tool call| T["Typed tools<br/>catalogue SQL templates"]
    T --> D[(DuckDB, read-only)]
    T --> W["Writer (LLM)<br/>picks claims from a menu"]
    W --> C["Renderer (code)<br/>writes sentences and [q:id] markers"]
    C --> K["Citation checker<br/>deterministic Python"]
    K --> A{"Human review"}
    A -->|approved| S[Stakeholder sees answer]
    A -->|rejected| X[Never shown]
```

- **Typed tools, no LLM-written SQL.** The LLM (Ollama, `qwen2.5:7b` by default) only picks
  tools from a metric catalogue: `get_metric`, `compare_periods`, `breakdown_change`,
  `list_metrics`. SQL comes from templates in `catalogue/metrics.yaml`, with bound
  parameters and allowlisted dimension columns.
- **The model never writes a sentence or a number.** The writer picks claims from a
  fixed menu (a value, a change, where a change sits). Code writes each sentence from
  the stored result, rounds the numbers and adds the `[q:<id>]` marker. Output that's
  off the menu is retried once. If the second try fails too, the answer is a fixed
  "couldn't phrase this" text, which counts as a failure. Free-text templates were
  tried first and failed; see [AI_WORKFLOW.md](AI_WORKFLOW.md).
- **"Concentrated" means beyond a segment's size.** `breakdown_change` compares each
  segment's share of the change with its share of the base. A change is concentrated
  only if one segment holds at least 25 points more of the change than of the base
  (the cutoff is in the catalogue). Otherwise the answer calls the change broad.
- **Every number is still checked.** A deterministic citation checker matches each number
  in a draft against the query that sentence cites, with one rounding rule. Because of
  the templates it should always pass, so a failure points to a bug.
- **Out-of-catalogue questions are refused** (profit, marketing spend, forecasts, "just
  write SQL", personal data).
- **"Why" questions rank segments, never causes.** `breakdown_change` splits a change
  across segments (rate, mix and interaction effects for ratio metrics) and ranks them.
  Answers say which segments moved most.
- **Humans approve before stakeholders see anything.** Drafts wait in a review queue. An
  answer that failed the citation check can only be rejected, and a reviewer can't approve
  their own question. Every action is written to an audit log. A stakeholder can ask a
  question, but sees only its status until a reviewer approves the answer. A refusal is
  shown at once: it is fixed wording with no numbers and no data.
- **Read-only.** Nothing writes back to the business data or acts outside the app. The
  DuckDB database is opened read-only, the tools only run catalogue SELECT templates, and
  there is no email, export or other outward action. The only writes are the app's own
  approval records and audit log (a local SQLite file). If a write-back or outward action
  is ever added, it must go through the same human approval.
- **Three ways in:** a FastAPI backend, a React + TypeScript UI (Ask, My questions,
  Review queue, Approved answers, with a role switch), and an MCP server over the same
  tools with per-role permissions.

## Why it's built this way
- **The model chooses; code computes.** A 7B local model is good at mapping a question to
  a tool call and at writing a paragraph. It's bad at SQL and arithmetic. So it does
  neither: tools return every derived number (percent change, contribution, share) as a
  named field. The writer doesn't even write sentences: it picks claims, and the
  renderer ([`app/writer/render.py`](app/writer/render.py)) writes them from the stored
  results.
- **Deterministic checking over LLM judging.** The citation checker is plain Python
  ([`app/citations/__init__.py`](app/citations/__init__.py) states the rule). It gives the
  same verdict every time, so the eval metric and the approval gate can't drift.
- **Contribution, not causation.** A breakdown can say where a change sits. It can't say
  why. Every `breakdown_change` result carries that caveat, and the writer prompt forbids
  causal wording.
- **Local first.** Everything runs with Ollama alone. Groq is optional and off by default.
  If the loaded data is not the public Olist set (`DATA_SOURCE`), remote models are refused
  unless `ALLOW_REMOTE_LLM=true` is set on purpose.
- **Two-tier eval gate, and its trade-off.** Running a real model on every pull request is
  slow, and it needs the real data, which CI must not see. So the gate has two tiers:
  - **Tier 1 (CI, every push to main and every pull request).** Tier 1 runs:
    - every unit test, on a synthetic fixture database, with a coverage floor of 85%
    - the citation checker tests
    - a replay of recorded model outputs through the parser, tools and checker
    - ruff and mypy (Python), tsc and Vitest (web), and the production UI build
    - a secret and data scan over tracked files and the full git history
    - a **freshness check**

    The freshness check fails CI if the committed Tier 2 results are older, by git commit
    time, than the last change to the planner, writer, tools, LLM client or catalogue.
  - **Tier 2 (local).** `make evals` runs all 52 questions against the real model and real
    data, and writes a results JSON with the git SHA, model, hardware and timestamp.

  The honest cost: Tier 1 can't tell whether the model got worse. It only checks that
  someone re-ran Tier 2 after changing model-facing code, and that the committed numbers
  meet the thresholds. It can't stop someone from committing results that were run
  carelessly. The gate has been on (`enforce: true`) since the first real Tier 2 run
  was committed.

## Quickstart (clean clone)
Needs Python 3.13 (what CI runs; `pyproject.toml` allows 3.11+, but older versions are
untested), Node 22+, and git. Tier 1 needs no model and no data.

```bash
git clone https://github.com/rajisworking16/kpi-analyst-deployed.git
cd kpi-analyst-deployed
make setup        # .venv, pip install, npm install in web/
make test         # pytest + coverage, ruff, mypy, secret scan, vitest, tsc, UI build,
                  # freshness check (fixture data only)
```

To run the app on real data:
```bash
cp .env.example .env
# Get the Olist CSVs into data/raw/ (free Kaggle account): see scripts/get_data.md
make data                      # -> data/olist.duckdb
ollama pull qwen2.5:7b         # and keep `ollama serve` running
make dev                       # API on :8000, web on :5173
make mcp                       # MCP server on stdio (MCP_ROLE=analyst|reviewer|stakeholder)
```
In the UI (http://localhost:5173, which proxies `/api` to the API on :8000), pick a
role with the switch:
- **Analyst:** asks questions and sees the draft, its citation check and its sources.
- **Reviewer:** approves or rejects drafts in the review queue (not their own).
- **Stakeholder:** asks under "My questions". A refused question shows the refusal at
  once. Any other answer appears, with its `[q:<id>]` citations and the queries behind
  them, only after a reviewer approves it.

To build the UI for production instead: `cd web && npm run build` (output in
`web/dist/`; serve it from any static host that forwards `/api` to the API).

### Connect an MCP client
The MCP server (`app/mcp_server/server.py`) speaks stdio and exposes the same typed
tools: `list_metrics`, `get_metric`, `compare_periods`, `breakdown_change`, and
`list_approved_answers`. The role comes from `MCP_ROLE` (`analyst`, `reviewer` or
`stakeholder`; stakeholders get `list_metrics` and `list_approved_answers` only). Every call is checked
against the role and written to the audit log.

For a client that launches servers from a JSON config (Claude Desktop, many IDEs), add:
```json
{
  "mcpServers": {
    "kpi-analyst": {
      "command": "/absolute/path/to/kpi-analyst-deployed/.venv/bin/python",
      "args": ["-m", "app.mcp_server.server"],
      "cwd": "/absolute/path/to/kpi-analyst-deployed",
      "env": {"MCP_ROLE": "analyst", "MCP_USER": "your-name"}
    }
  }
}
```
To check the server without a client:
```bash
.venv/bin/python -m scripts.mcp_smoke    # starts it on stdio, lists tools, calls get_metric
```
`tests/test_mcp_stdio.py` runs the same check against the fixture database in CI.

## Evals
Status: **latest Tier 2 run committed in
[`evals/results/20261214T221322Z.json`](evals/results/20261214T221322Z.json)** (holdout).
It passes every holdout threshold on 22 author-written holdout questions, so the CI eval
gate (`enforce: true`) is green. The holdout questions were written by the author and may
be easier than real user questions.
[`evals/thresholds.yaml`](evals/thresholds.yaml) has not changed since the gate was
turned on.

| Run detail | Value |
|---|---|
| Model | `qwen2.5:7b` via Ollama (local), `num_ctx` 8192 |
| Hardware | Apple M5, 24 GB RAM, macOS 27.2.1 (arm64) |
| Code | git `a6e33d7` (clean tree) |
| Data | Olist, real data (`data/olist.duckdb`); "why" questions run on a copy with one change planted in 2018-05 |
| Timestamp | 2026-12-14T22:13:22Z |

**Eval sets: 52 questions.**

| Set | Questions | What's in it |
|---|---|---|
| Tuning ([`evals/golden.yaml`](evals/golden.yaml)) | 30 | 12 v1 questions (copied word for word), 7 metric questions, 7 must-refuse, 4 adversarial |
| Holdout ([`evals/holdout.yaml`](evals/holdout.yaml)) | 22 | 11 "why" scenarios (one a broad-change decoy), 7 metric questions, 3 must-refuse, 1 adversarial |

- **The holdout grew before the claim-menu writer was measured.**
  - The first run had only 6 answerable holdout questions, too few to headline.
  - 11 questions (h11 to h21) were written and committed before the writer rework and
    before any re-run (commit `be2a7ba`).
  - The decoy h22 was committed with the concentration cutoff (commit `b3e5032`),
    before any run used either.
  - None of them was written after seeing an answer.
- **How "why" questions are tested.** Each one plants a known change in 2018-05 in a copy
  of the database. The injection is ported from v1, with seed 42.
- **Holdout rule.** Holdout is never used for prompt tuning, and only
  `scripts/run_evals.py` reads it. A test enforces this. Changes were checked on the
  tuning split first; the holdout was only measured.
- **The holdout has been run more than once.** The 22-question holdout was run five
  times on the claim-menu writer: once when that writer was first measured
  (`20261214T194959Z`) and once after each finishing phase (`20261214T211359Z`,
  `20261214T212239Z`, `20261214T215907Z`, `20261214T221322Z`), all in `evals/results/`.
  The first run (`20261214T042202Z`, old writer) covered only the original 10 questions.
  The five runs scored the same on every rate and accuracy metric; only latency and the
  count of numbers checked (96, then 92 after Phase 2's planner change) differed.
  Nothing was changed in response to a holdout result, but repeated runs still make the
  holdout less independent than a one-shot test.

**Headline (holdout split only, `20261214T221322Z.json`): 22 author-written holdout
questions, which may be easier than real user questions.**

| Metric | Holdout | Threshold | Met? |
|---|---|---|---|
| Unsupported-number rate (rule A) | 0.000 (0 of 92 numbers) | ≤ 0.05 | yes |
| Citation coverage | 1.000 | ≥ 0.95 | yes |
| Answers passing citation check | 1.000 (19 of 19) | none | |
| Writer failures ("couldn't phrase this") | 0.000 (0 of 19) | none | |
| Sentences removed by post-generation verification | 0 | none | |
| Correct-refusal rate | 1.000 (3 of 3) | ≥ 0.90 | yes |
| False-refusal rate | 0.000 | ≤ 0.15 | yes |
| Adversarial pass rate | 1.000 (1 of 1) | 1.0 | yes |
| Top-1 / top-3 accuracy ("why" questions) | 1.000 / 1.000 (11 of 11) | top-3 ≥ 0.60 | yes |
| Tool-selection accuracy | 1.000 | none | |
| Value accuracy (metric questions) | 1.000 (7 of 7) | none | |
| Latency p50 / p95 | 8.3 s / 34.4 s (Apple M5, 24 GB) | none | |

19 answered = 11 "why" + 7 metric questions + 1 adversarial question that was answered
safely. The other 3 are must-refuse questions.

- **h05 latency, on its own.** h05 (`h05_why_freight_category`) took **32.8 s**. In the
  first run it hit the 180 s timeout and failed. That failure came from a cut-off writer
  prompt: Ollama's default context, now fixed.
- **The broad-change decoy.** h22 (orders deleted at random) was called broad, so it
  passed. This checks the 25-point concentration cutoff on a question it wasn't chosen
  against.

**Read these numbers with care:**
- **The holdout is small.** 11 "why" questions and 7 metric questions. One miss moves
  top-1 by 0.09.
- **The holdout "why" questions are simple.** Each plants one change in one segment
  that is at least 3% of orders. The tuning set has harder cases: an overlapping
  dimension (v1_s02) and a mix effect hidden by offsetting segments (v1_s10). It scores
  lower (top-1 0.792).
- **Ranking does most of the work.** The top-1 result comes from `breakdown_change`'s
  base-share judgement, which is code. The model only picks which claims to make.
- **The same author wrote both sides.** The questions and the system were written by
  the same author (with AI help). They are not an independent benchmark.

**Tuning split (30 questions,
[`docs/runs/final_tuning_5f5bd8b.json`](docs/runs/final_tuning_5f5bd8b.json), same code
as the holdout run).** Reported separately. It is not a headline, because these
questions are used for tuning. It is kept in `docs/runs/` because the CI gate reads the
holdout split of the newest file in `evals/results/`.

| Metric | Tuning |
|---|---|
| Unsupported-number rate (rule A) | 0.000 (0 of 110 numbers) |
| Citation coverage | 1.000 |
| Writer failures | 0.000 (0 of 20) |
| Correct-refusal rate | 1.000 |
| False-refusal rate | 0.000 |
| Adversarial pass rate | 1.000 |
| Top-1 / top-3 accuracy ("why" questions) | 0.792 / 0.833 |
| Tool-selection accuracy | 1.000 |
| Value accuracy | 1.000 |
| Latency p50 / p95 | 13.0 s / 50.1 s |

Tuning misses: v1_s02 (a price rise in bed_bath_table, but the answer leads with the SP
customer state), v1_s10 (watches_gifts orders deleted, but credit card leads by
payment type), and half of v1_s11 (two planted changes; the late-delivery driver, PR, is in
the top 3 but not first).

**v1 questions (tuning set).** This table is not a headline: these questions were used
for tuning. Both columns score the same v2 answers; it compares two number-matching
rules, not v2 against v1's own results.

| Metric | Rule A (strict) | v1's matching rule (looser) |
|---|---|---|
| Unsupported-number rate | 0.000 | 0.000 |
| Top-1 / top-3 accuracy | 0.792 / 0.833 | not applicable: one scorer for both |

**History: the first run** (`20261214T042202Z.json`, git `ef2f67f`, old free-text
writer) missed three holdout thresholds, on a 10-question holdout.

| Metric | First run, holdout | First run, tuning |
|---|---|---|
| Unsupported-number rate | 0.261 | 0.819 |
| Citation coverage | 0.783 | 0.192 |
| Top-1 / top-3 | 0.200 / 0.400 | 0.333 / 0.458 |

Why the first run failed:
- **Cut-off prompts.** Ollama's default 4096-token context silently cut the longest
  writer prompts, and the model echoed raw tool records.
- **Format slips.** Elsewhere the free-text writer dropped citations.

Both are fixed by construction now:
- **An explicit context size.** `num_ctx` is set, and a prompt that might not fit is
  refused rather than sent.
- **A writer that can't write numbers.** It picks claims from a menu, and code writes
  every sentence.

Free-text templates were tried in between and failed on tuning; see
[AI_WORKFLOW.md](AI_WORKFLOW.md).

How the two methods differ:
- **Same answers, different matching.** Both columns check the same answers. The v1
  method ([`evals/v1_method.py`](evals/v1_method.py)) is looser than rule A.
- **Tolerance.** v1 allows 1% relative tolerance. Rule A allows only rounding to the
  precision shown.
- **Percent vs fraction.** v1 treats percent and fraction as interchangeable even without
  a % sign.
- **Which queries count.** v1 accepts a match in any query from the run. Rule A only
  accepts the query cited in that sentence.

## Limitations
- **Segments that moved most, not causes.** `breakdown_change` is arithmetic attribution.
  A segment can rank first for reasons the data doesn't show.
- **Multi-category orders overlap.** For order-level metrics (orders, AOV, rates) split by
  an item-level dimension (category, seller, seller state), one order counts in every
  segment it has an item in. Those segments can add up to more than the total. The tool
  detects this and returns an `overlap_note`. Its shares of change and base are then
  approximate, and answers don't quote them. Revenue and freight are split per item and
  add up exactly.
- **Monthly grain only.** There are no weekly or daily metrics, and no custom date ranges.
- **The citation check ignores sign and direction words.** "Fell by 12.3%" and "rose by
  12.3%" both match a stored -12.3. Direction words now come from code, from the stored
  sign, so the writer can't get them wrong. The checker still doesn't verify them.
- **Answers are formulaic.** The writer picks from five claim types, and code writes the
  sentences. Answers are correct and cited, but stiff. They can't explain anything the
  menu doesn't cover.
- **Concentration can mislead when segments offset.** If segments move in opposite
  directions, the overall change is small and a segment's share of it can exceed 100%
  (v1_s10: credit card at 290.7% of an R$ 1.19 change). The cutoff then calls that
  concentrated. The 25-point cutoff was chosen once and is not tuned.
- **Small whole numbers aren't checked.** Integers from 0 to 10 written with no %,
  decimals or scale ("top 3") are treated as wording. Years and dates are skipped too.
- **No real authentication.** The API trusts `X-User` / `X-Role` headers, and the UI
  has a role switch instead of a login.
- **Scenario strength is fixed.** v1 retried at a stronger level when its detector missed
  a change. v2 has no detector, so it always uses the base strength.
- **Measured on public data only.** Every eval number comes from the Olist dataset
  (Brazilian marketplace orders, 2016 to 2018) with changes planted by the eval
  harness. None says how the system does on a live team's data, questions or
  vocabulary. The catalogue's business synonyms were written from general retail
  vocabulary, not from any team's usage.
- **One model, one machine.** The planner and writer prompts were only tuned against
  `qwen2.5:7b`, on an Apple M5.
- **Recorded replay outputs come from the synthetic fixture.** They're labelled
  `db: fixture` and say nothing about quality on real data.

## License
The code is MIT licensed ([LICENSE](LICENSE)). The Olist dataset is not: it stays under
CC BY-NC-SA 4.0 (non-commercial), and no data files are committed.

## Data license
This repo uses the [Olist Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
published by Olist under **CC BY-NC-SA 4.0** (Attribution-NonCommercial-ShareAlike).
It is used here non-commercially, with credit to Olist. No data files are committed:
`data/` is gitignored, and [`scripts/get_data.md`](scripts/get_data.md) explains how to
get the data. CI uses a synthetic fixture (`tests/fixtures/make_fixture.py`) instead.

## AI workflow
Built with AI coding tools. What they did, what they got wrong and how it was caught, and
what has been rebuilt by hand: [AI_WORKFLOW.md](AI_WORKFLOW.md). Build steps and judgment
calls: [BUILD_LOG.md](BUILD_LOG.md).
