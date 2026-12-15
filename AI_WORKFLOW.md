# AI_WORKFLOW.md

This repo was built with an AI coding tool (Claude Code) and is being learned and rebuilt by hand by its owner. This file is the honest record of that.

## Tools used
| Tool | Used for |
|---|---|
| Claude Code | Built steps 1a to 8 (catalogue, tools, citations, planner/writer, approvals, API, evals + CI, web, MCP) from CLAUDE.md and the owner's decisions; see BUILD_LOG.md |

## Where AI helped
Codex is not listed: `AGENTS.md` exists so Codex could be used, but no commit, log or note in this repo shows Codex doing any work.

- 2026-12-13, steps 1a to 8 (BUILD_LOG.md): Claude Code wrote the implementation from CLAUDE.md and the owner's decisions: DuckDB schema, loader and synthetic CI fixture; metric catalogue and Pydantic-validated tools; citation checker; planner, writer and pipeline; approval state machine and audit log; FastAPI API; eval harness (scenario injection ported from v1, replay recordings, freshness gate) and CI; React UI; MCP server. Tests at each step are listed in BUILD_LOG.md.
- 2026-12-13, app/tools/decompose.py: found that the build prompt's rate + mix split could not sum to the overall change, and added the interaction term with a test that shows the gap (BUILD_LOG.md, judgment calls).
- 2026-12-14, app/llm/client.py: diagnosed the silent prompt truncation (Ollama's default `num_ctx`) by comparing `prompt_eval_count` across context sizes (failure table below).
- 2026-12-14, app/writer and app/tools/breakdown_change.py: built the claim-menu writer and base-share ranking after the template writer failed on tuning (owner approved; writer rework section below).
- 2026-12-14, finishing phases 0 to 4 (docs/FINISHING_LOG.md): added mypy, the secret and data scan, the coverage floor and the UI build to CI; the stakeholder ask view; the MCP stdio smoke check; FIELD_NOTES.md; the README honesty pass.

## Where AI was wrong, and how it was caught
| Date | Module | What was wrong | How it was caught (test / eval / review) | Fix |
|---|---|---|---|---|
| 2026-12-13 | tests/test_tools.py | Claude built test SQL with f-strings (a month expression pasted into the query text) and silenced the warning with `# noqa: S608` instead of avoiding it | `make test` (ruff S608, then F541/E501 after a half-done rewrite) | Wrote the expression literally in the SQL strings; values stay bound with `?`; no `noqa` needed |
| 2026-12-13 | app/tools/records.py, app/writer | Claude made query ids look like `q_3fa9c2d1` and asked the writer for prose with `[q:<id>]` markers. qwen2.5:7b wrote `[q:q_...]` / `[q_...]` and put every marker at the end of the paragraph, so all numbers failed the citation check | A live Ollama run of "Why did revenue drop?" on the fixture (0 of 5 numbers supported) | Ids are now bare 8-hex (`[q:3fa9c2d1]`); the writer returns JSON sentences with a `cite` list and `app/writer/render.py` places each marker inside its sentence |
| 2026-12-13 | app/api (step 5, logged late) | Claude wrote FastAPI dependencies as `Depends(...)` defaults and a test that passed `json=` to a GET request | `make test` (ruff B008; pytest TypeError) | `Annotated[...]` dependency aliases; the test sends a body only on POST |
| 2026-12-13 | evals (step 6, logged late) | The planner prompt's docstring and the scenario CLI both referenced `holdout.yaml`, against the rule that nothing but the eval runner reads the holdout set | The new isolation test `test_nothing_but_run_evals_reads_the_holdout_set` | Docstring reworded; the inject CLI removed (the runner does injection) |
| 2026-12-13 | tests/test_freshness.py (step 6, logged late) | Test commits used tiny Unix times (1000), which git rejects as a date | pytest (git commit exit 128) | Times offset from a realistic base |
| 2026-12-13 | evals/scoring.py (step 6, logged late) | Segment matching had no trailing word boundary, so state `SP` would match "spread" | Self-review while writing `test_mentions_in_order_with_word_boundaries`, which now guards it | Trailing boundary, except for 8-character seller-id prefixes |
| 2026-12-13 | app/mcp_server | A regex rewrite of the tool wrappers left unbalanced parentheses; a tool returning a list came back as one MCP content block per item | ruff (syntax error); `test_stakeholder_sees_only_approved_answers` | Wrappers rewritten by hand; the tool returns `{"answers": [...]}` |
| 2026-12-14 | tests/test_freshness.py, CI | `test_this_repo_passes_while_not_enforced` asserted the real repo passes the gate, which only holds while `enforce: false`; it would fail the moment real results missed a threshold. Also put the gate step before tsc/Vitest, so a red gate skipped them | The first enforced run: the test failed locally, and CI run 49212100426 skipped tsc and Vitest | Test now checks only that a fresh real-data run is committed (threshold verdict left to the gate step); gate step moved last in CI and `make test` |
| 2026-12-14 | app/llm/client.py | Never set Ollama's `num_ctx`, so calls used its 4096-token default. The longest writer prompts (about 4,300 tokens: 5 breakdowns by seller id) were silently cut to 2,050 tokens, so the model never saw its instructions and echoed a query record back. That produced 3 of 20 tuning answers with 42-46 uncited numbers each, and the slowest writer calls | First Tier 2 run (tuning rows only); confirmed by re-sending the s02 prompt: `prompt_eval_count` 2,050 at the default, 4,308 with `num_ctx` 16384 | `num_ctx` (LLM_NUM_CTX, 8192) and `num_predict` set on every call; a prompt that might not fit is refused before sending; writer prompt trimmed to the fields it needs |
| 2026-12-14 | app/writer | My first rework design (sentence templates with `{}` slots, the model choosing fields) failed: across four tuning iterations, 5 to 13 of 20 answers ended as "couldn't phrase this". The model typed numbers and segment names into templates and mismatched slots. See the table below | Tuning-split runs, iterations 1-4 (`writer_failure_rate`) | Owner approved replacing it with a fixed claim menu (the model picks claim types; code writes every sentence) plus base-share ranking in `breakdown_change` |
| 2026-12-14 | app/planner/prompt.py, app/writer | Phase 2 moved business synonyms and the month grain into the catalogue and planner prompt. With the new prompt the planner broke "why did revenue drop and late deliveries rise?" down by all five revenue dimensions (not three); with eight results the writer picked only revenue claims and late deliveries went unmentioned. Tuning top-3 fell from 0.833 to 0.792 (`docs/runs/phase2_tuning_635f819.json` vs `evals/results/20261214T194959Z.json`) | Tuning-split run after the change, compared per question with the previous report | General coverage rule in `app/writer/claims.py::cover_every_metric`: a fetched metric with no claim gets default claims (its change and its most concentrated breakdown). Tuning top-3 back to 0.833 (`docs/runs/phase2_tuning_896a031.json`) |
| 2026-12-14 | scripts/check_secrets.py, tests/test_check_secrets.py | Claude's test for the new secret scan held a literal PEM private-key header, so the scan's `--history` mode flagged the commit that added it (a6e33d7). Claude also chained `make test ... \| grep ... && git commit`, so the commit ran even though pytest had failed (f29fac5 was committed with that test red) | `make test` (the scan's own repo test, `test_this_repo_passes_with_history`) | The test builds the fake key text at runtime; the scanner skips its own source and test file, which hold patterns, not keys. a6e33d7 was not rewritten, because the final holdout report records that SHA. Commits are now made only after reading the test result |

## Writer rework: why free-text templates were dropped (2026-12-14)
Goal: rule A by construction, so the model never writes a number. The first design had
the model write sentence templates with holes, plus slots naming the result field for
each hole. Tuning split only; holdout answers were not read.

| Iter | Change tried | Writer failures (of 20 answered) | Unsupported (rule A) | Top-1 / top-3 |
|---|---|---|---|---|
| 1 | templates + slots, values shown in the prompt | 13 | 0.000 | 0.083 / 0.083 |
| 2 | values hidden from the prompt | 11 | 0.000 | 0.250 / 0.417 |
| 3 | every validation error reported at once, valid fields listed | 5 | 0.000 | 0.375 / 0.375 |
| 4 | named holes (`{value}`, `{segment}`) | 5 | 0.000 | 0.208 / 0.333 |

Why it failed: qwen2.5:7b treats a template as prose.
- **Values typed in.** It copied values it could see, then typed months ("April 2018")
  and segment names into templates.
- **Slot mistakes.** It listed slots out of order, borrowed field names from the
  example, and, given named holes, wrote full paths with digits (`{segments[0].value}`).
- **Fixes traded failures.** Each fix removed one failure mode and exposed another.
  Failures stalled at 5 of 20, and top-3 stayed far below 0.60.

What replaced it:
- **A fixed claim menu.** The model only picks claims (`level`, `segment_value`,
  `list`, `change`, `breakdown`) and result ids. `app/writer/render.py` writes every
  sentence, so no template, digit or slot error is possible.
- **Base-share ranking in the tool.** Ranking moved into `breakdown_change`. It now says
  whether a change is concentrated beyond the segment's share of the base (cutoff fixed
  in the catalogue before any run). Top-3 had been low because answers led with
  segments that are simply large (credit card is about 78% of orders).

## Eval gate failure and fix (2026-12-14)
The CI eval gate (`enforce: true`, thresholds in `evals/thresholds.yaml`, unchanged
since) failed on the first real Tier 2 run. Every number below is copied from the
holdout split of the named report in `evals/results/`.

| Report | git | Holdout questions | Citation coverage (min 0.95) | Unsupported-number rate (max 0.05) | Top-3 (min 0.60) | Gate |
|---|---|---|---|---|---|---|
| `20261214T042202Z.json` | ef2f67f | 10 | 0.783 | 0.261 | 0.4 | fail |
| `20261214T194959Z.json` | 37f90a7 | 22 | 1.0 | 0.0 | 1.0 | pass |
| `20261214T211359Z.json` (finishing Phase 0) | 6fca240 | 22 | 1.0 | 0.0 | 1.0 | pass |
| `20261214T221322Z.json` (final) | a6e33d7 | 22 | 1.0 | 0.0 | 1.0 | pass |

What failed, and what fixed it (details in the table above and the writer rework
section below):
- **Cut-off prompts.** Ollama's default 4096-token context silently truncated the
  longest writer prompts. Fixed by setting `num_ctx` and refusing prompts that might
  not fit.
- **The model wrote numbers.** The free-text writer dropped or misplaced citations.
  Fixed by construction: the model picks claims from a menu, and code writes every
  sentence and number. Post-generation verification (`app/citations/verify.py`) now
  also removes any sentence it can't trace, though evals score the draft before
  removal, so it can't improve the metrics.
- **Ranking by size, not by change.** Top-3 was low because answers led with large
  segments. Fixed in `breakdown_change` with a base-share comparison and a cutoff set
  before any run.
- **What did not happen:** no threshold was changed, `enforce` was never set to false
  after the first committed run, and holdout questions were never used for tuning. The
  holdout did grow (6 to 18 answerable questions) before the claim-menu writer was
  measured; those questions were committed before any run used them.

## What I rebuilt by hand
Intentionally blank until the January 2027 rebuild-by-hand pass. No part of this project is interview-claimed until then.

| Module | Date rebuilt | Can narrate? |
|---|---|---|
| Catalogue + typed tools | | |
| Planner + refusals | | |
| Citation checker | | |
| Approvals + audit log | | |
| Evals + CI gate | | |
| React review screen | | |
| MCP server | | |

## What I'd still not trust without review
- **All of the code, until I rebuild it.** As of 2026-12-14 no module has been rebuilt by hand (table above).
- **Identity.** The API trusts `X-User` / `X-Role` headers and the MCP server trusts `MCP_ROLE`; there is no login (FIELD_NOTES.md, Authentication).
- **Load and cost.** No rate limits or request queue; one local 7B model serves one request at a time well (FIELD_NOTES.md, Rate limits).
- **Operations.** Local only, no structured logging, tracing or deployment setup (FIELD_NOTES.md, Logging, Deployment).
- **Citation check blind spots.** Sign and direction words are not verified by the checker, and whole numbers 0 to 10 are skipped (README Limitations).
- **Attribution edge cases.** `breakdown_change` can call a change concentrated when segments offset (v1_s10), and shares are approximate when segments overlap (README Limitations).
- **The eval numbers as a quality claim.** 22 author-written holdout questions, run five times on the final writer (four of them during finishing), one model on one machine, public data only. Not evidence of how it does on a real team's questions.
