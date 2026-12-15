# AGENTS.md (for Codex). Same rules as CLAUDE.md; keep the two in sync.

## What this repo is
A governed metric-answering agent. The LLM picks typed tools from a metric catalogue and never writes raw SQL. Every number is cited to a stored query, out-of-catalogue questions are refused, and answers need human approval before stakeholders see them. An eval harness acts as a two-tier CI gate. There's a React + TypeScript UI and an MCP server over the same tool layer.

The owner (Pranav) will learn this codebase module by module after it's built, rebuilding each core by hand. **Write code that's easy to learn from:** small files, clear names, a short docstring at the top of each module saying what it does and why. Choose clarity over cleverness.

## Hard rules
1. **No paid APIs.** No OpenAI, Anthropic, or Hugging Face hosted inference calls. LLM access goes only through `app/llm/client.py`, which targets Ollama (`http://localhost:11434`) by default and Groq (free tier) only if `GROQ_API_KEY` is set. Everything must work with Ollama alone.
2. **The LLM never writes SQL.** SQL comes only from templates in `catalogue/metrics.yaml`, rendered with validated parameters. Use parameter binding for values, and allowlists for dimension and column names.
3. **The citation checker is deterministic Python.** No LLM call inside `app/citations/`.
4. **Never fake measurements.**
   - Don't write numbers into README, docs, or results files unless a script in this repo produced them. Use `[TBD: measured by scripts/run_evals.py]` until then.
   - Don't report tuning-set scores as headline numbers. Report the held-out split separately.
5. **Never say "deployed to" a team** in docs. Use "built, awaiting live run" until told otherwise.
6. **Log AI mistakes honestly.** When you (the AI) make a mistake that a test or a run catches, add an entry to `AI_WORKFLOW.md`: what was wrong, how it was caught, and what fixed it.
7. **Secrets** live in `.env` (gitignored) only. Commit `.env.example`.
8. **Data files are never committed.** `data/` is gitignored. `scripts/get_data.md` explains where to get Olist (Kaggle) and states the CC BY-NC-SA license.
9. **Real client data stays local.** The Groq fallback sends prompts and query results off the machine. It may only be used with Olist data. Once a live team's data is loaded, `app/llm/client.py` must refuse Groq unless `ALLOW_REMOTE_LLM=true` is set on purpose. The same rule applies to any other hosted model.

## Design rules that close known gaps
**A. Citations and derived numbers.** The writer may only state numbers that a tool returned. Tools compute every derived value themselves (percent change, share, difference, average) and return it as a named field in the query record. The writer never does arithmetic. The citation checker matches each number in the draft against the cited query's result values with one written rounding rule: a draft number matches if it equals the stored value after rounding to the precision the draft shows (for example, 12.3% matches 0.12347 stored as a ratio, or 12.347 stored as a percent). Put this rule in a module docstring in `app/citations/` and test it on edge cases (percent vs ratio, thousands separators, currency symbols, negatives, years and dates that are not metrics).

**B. CI data fixture.** CI never sees the real Olist data. `tests/fixtures/make_fixture.py` builds a tiny synthetic DuckDB with the same schema (a few hundred rows, fixed seed). Every Tier 1 test runs against that fixture, and expected values in Tier 1 tests come from the fixture, not from the real data.

**C. Eval freshness uses git, not file times.** A CI checkout gives every file the same mtime, so mtimes mean nothing. The freshness check compares the git commit time of the latest `evals/results/*.json` (`git log -1 --format=%ct -- <path>`) with the latest commit touching `app/planner`, `app/writer`, `app/tools`, `app/llm`, or `catalogue/`. CI must check out with `fetch-depth: 0`. Each results JSON also stores the git SHA it was run against, the model name, a hardware note, and a timestamp.

**D. Honest eval reporting.**
- Every eval question is tagged `split: tuning` or `split: holdout`, and `source: v1` or `source: v2`. `evals/holdout.yaml` is never read by any prompt-tuning script.
- The 12 v1 questions are in the tuning split, because their purpose is the like-for-like v1 comparison. Any v1 comparison table must be labelled "v1 questions (tuning set)".
- The README's headline numbers come from the holdout split only, reported separately from the tuning split.
- Report every metric, including the bad ones: unsupported-number rate, citation coverage, correct-refusal rate, false-refusal rate, top-3 accuracy, p50/p95 latency with hardware.

## Layout
```
app/
  catalogue/      # loads + validates metrics.yaml (Pydantic)
  tools/          # typed tools: get_metric, list_metrics, compare_periods, breakdown_change
  planner/        # LLM prompt -> ToolCall | Refusal
  writer/         # LLM drafts answer with [q:<id>] citation markers
  citations/      # deterministic number-to-query checker
  approvals/      # pending/approved/rejected state machine + audit log
  llm/client.py   # Ollama default, Groq optional
  api/            # FastAPI routes
  mcp_server/     # MCP server reusing app/tools, per-role permissions, audit
catalogue/metrics.yaml
evals/
  golden.yaml     # questions, expected tool call or refusal, expected values
  holdout.yaml    # never used for prompt tuning
  recorded/       # recorded LLM outputs for CI replay
  results/        # committed JSON from local full runs
scripts/          # load_data.py, run_evals.py, record_llm_outputs.py
web/              # React + TypeScript (Vite): Ask, Review, Approved screens
tests/
.github/workflows/ci.yml
```

## Eval gate (two tiers)
- **Tier 1, in CI on every PR:**
  - pytest
  - Vitest
  - ruff
  - tsc
  - schema and template tests
  - citation checker unit tests
  - replay of `evals/recorded/` through the planner parser and citation checker
  - a freshness check (rule C): the latest committed `evals/results/*.json` must be newer, by git commit time, than the last commit to `app/planner`, `app/writer`, `app/tools`, `app/llm`, or `catalogue/`, and must meet the thresholds in `evals/thresholds.yaml`
  - all of the above run against the fixture DuckDB (rule B), never real data
- **Tier 2, local:** `python scripts/run_evals.py` runs the full golden and holdout sets against Ollama, then writes results JSON including model name, hardware note, and timestamp.

## Commands
```
make setup       # venv, pip install, npm install in web/
make data        # load Olist CSVs from data/raw into data/olist.duckdb
make test        # pytest + vitest + ruff + tsc
make evals       # full local eval run (needs Ollama running)
make dev         # API on :8000, web on :5173
make mcp         # run MCP server (stdio)
```

## Working style
- Build in this order, and commit at each step with a clear message:
  1. catalogue + tools
  2. citations
  3. planner/writer
  4. approvals
  5. API
  6. evals + CI
  7. web
  8. MCP
- Write tests alongside each module, not at the end.
- Before claiming any step is done, run `make test`.
- Port the v1 eval questions from the `ai-kpi-analyst` repo (12 questions) into `evals/golden.yaml` unchanged. Add new ones separately, so the v1 comparison stays fair. If a v1 question is outside the catalogue, its expected outcome is a refusal. Record that; don't quietly add a metric just to answer it.
- The Ollama model name comes from config (`LLM_MODEL` in `.env`), default `qwen2.5:7b` (same tag v1 used, for a like-for-like comparison).
- Stop and ask the owner before: adding any dependency that needs an API key, changing the two-tier eval design, or letting the LLM touch SQL in any way.
- Keep README sections:
  - What it does
  - Why it's built this way
  - Quickstart (clean clone)
  - Evals (with real numbers or TBD)
  - Limitations
  - Data license
  - AI workflow link
