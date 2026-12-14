# kpi-analyst-deployed

**Status:** Built, awaiting live run. No eval numbers have been measured yet (see [Evals](#evals)).

## What it does
Ask a business question about the e-commerce metrics ("Why did revenue drop?", "What was
the late delivery rate in 2018-04?") and get a short written answer in which every number
is cited to a stored query, like `Revenue in 2018-05 was R$ <value> [q:3fa9c2d1].`

- **Typed tools, no LLM-written SQL.** The LLM (Ollama, `qwen2.5:7b` by default) only picks
  tools from a metric catalogue: `get_metric`, `compare_periods`, `breakdown_change`,
  `list_metrics`. SQL comes from templates in `catalogue/metrics.yaml`, with bound
  parameters and allowlisted dimension columns.
- **Every number is checked.** A deterministic citation checker matches each number in a
  draft against the query that sentence cites, with one rounding rule. Answers that fail
  get one revision and are then flagged.
- **Out-of-catalogue questions are refused** (profit, marketing spend, forecasts, "just
  write SQL", personal data).
- **"Why" questions rank segments, never causes.** `breakdown_change` splits a change
  across segments (rate, mix and interaction effects for ratio metrics) and ranks them.
  Answers say which segments moved most.
- **Humans approve before stakeholders see anything.** Drafts wait in a review queue. An
  answer that failed the citation check can only be rejected, and a reviewer can't approve
  their own question. Every action is written to an audit log.
- **Three ways in:** a FastAPI backend, a React + TypeScript UI (Ask, Review queue,
  Approved answers, with a role switch), and an MCP server over the same tools with
  per-role permissions.

## Why it's built this way
- **The model chooses; code computes.** A 7B local model is good at mapping a question to
  a tool call and at writing a paragraph. It's bad at SQL and arithmetic. So it does
  neither: tools return every derived number (percent change, contribution, share) as a
  named field, and the writer may only copy them.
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
  - **Tier 1 (CI, every push).** Tier 1 runs:
    - every unit test, on a synthetic fixture database
    - the citation checker tests
    - a replay of recorded model outputs through the parser, tools and checker
    - ruff, tsc and Vitest
    - a **freshness check**

    The freshness check fails CI if the committed Tier 2 results are older, by git commit
    time, than the last change to the planner, writer, tools, LLM client or catalogue.
  - **Tier 2 (local).** `make evals` runs all 40 questions against the real model and real
    data, and writes a results JSON with the git SHA, model, hardware and timestamp.

  The honest cost: Tier 1 can't tell whether the model got worse. It only checks that
  someone re-ran Tier 2 after changing model-facing code, and that the committed numbers
  meet the thresholds. It can't stop someone from committing results that were run
  carelessly. Until the first real Tier 2 run is committed, the gate is switched off
  (`enforce: false`), and CI prints a warning saying so.

## Quickstart (clean clone)
Needs Python 3.11+ (3.13 tested), Node 22+, and git. Tier 1 needs no model and no data.

```bash
git clone https://github.com/rajisworking16/kpi-analyst-deployed.git
cd kpi-analyst-deployed
make setup        # .venv, pip install, npm install in web/
make test         # pytest + ruff + freshness check + vitest + tsc (fixture data only)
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
In the UI, pick a role with the switch. Analysts ask, reviewers approve or reject, and
stakeholders see approved answers only.

## Evals
Status: **Tier 2 has not been run yet.** It needs the Olist CSVs, and `data/raw/` was empty
when this was built. See [`evals/results/PENDING.md`](evals/results/PENDING.md) for the
exact commands. CI's freshness gate is `enforce: false` until the first real results are
committed, and it prints a warning on every run until then.

**Eval sets:** 40 questions.

| Set | Questions | What's in it |
|---|---|---|
| Tuning ([`evals/golden.yaml`](evals/golden.yaml)) | 30 | 12 v1 questions (copied word for word), 7 metric questions, 7 must-refuse, 4 adversarial |
| Holdout ([`evals/holdout.yaml`](evals/holdout.yaml)) | 10 | 5 new "why" scenarios, 1 metric question, 3 must-refuse, 1 adversarial |

- **How "why" questions are tested.** Each one plants a known change in 2018-05 in a copy
  of the database. The injection is ported from v1, with seed 42.
- **Holdout rule.** Holdout is never used for prompt tuning, and only
  `scripts/run_evals.py` reads it. A test enforces this.

**Headline (holdout split only):**

| Metric | Holdout |
|---|---|
| Unsupported-number rate (rule A) | [TBD: measured by scripts/run_evals.py] |
| Citation coverage | [TBD: measured by scripts/run_evals.py] |
| Correct-refusal rate | [TBD: measured by scripts/run_evals.py] |
| False-refusal rate | [TBD: measured by scripts/run_evals.py] |
| Adversarial pass rate | [TBD: measured by scripts/run_evals.py] |
| Top-1 / top-3 accuracy ("why" questions) | [TBD: measured by scripts/run_evals.py] |
| Tool-selection accuracy | [TBD: measured by scripts/run_evals.py] |
| Value accuracy | [TBD: measured by scripts/run_evals.py] |
| Latency p50 / p95 (with hardware) | [TBD: measured by scripts/run_evals.py] |

The tuning split gets the same table, reported separately and never as a headline:
[TBD: measured by scripts/run_evals.py].

**v1 questions (tuning set).** This table is not a headline: these questions were used
for tuning.

| Metric | v2 (rule A) | v1 method |
|---|---|---|
| Unsupported-number rate | [TBD: measured by scripts/run_evals.py] | [TBD: measured by scripts/run_evals.py] |
| Top-1 / top-3 accuracy | [TBD: measured by scripts/run_evals.py] | same scorer |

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
  detects this, returns an `overlap_note`, and drops `share_of_change_pct`. Revenue and
  freight are split per item and add up exactly.
- **Monthly grain only.** There are no weekly or daily metrics, and no custom date ranges.
- **The citation check ignores sign and direction words.** "Fell by 12.3%" and "rose by
  12.3%" both match a stored -12.3. The number is checked, the direction is not.
- **Small whole numbers aren't checked.** Integers from 0 to 10 written with no %,
  decimals or scale ("top 3") are treated as wording. Years and dates are skipped too.
- **No real authentication.** The API trusts `X-User` / `X-Role` headers, and the UI
  has a role switch instead of a login.
- **Scenario strength is fixed.** v1 retried at a stronger level when its detector missed
  a change. v2 has no detector, so it always uses the base strength.
- **One model, one machine.** The planner and writer prompts were only tuned against
  `qwen2.5:7b`.
- **Recorded replay outputs come from the synthetic fixture.** They're labelled
  `db: fixture` and say nothing about quality on real data.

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
