# BUILD_LOG.md

One line per build step: step, commit, tests passing at that commit. A step's line is
added in the next commit, because a commit can't contain its own hash.

| Step | Commit | Tests (pytest / vitest) |
|---|---|---|
| 1a schema, loader, fixture | fb8127b | 11 / - |
| 1b catalogue + tools | 348133c | 53 / - |
| 2 citations | 0d6a686 | 82 / - |
| 3 planner/writer/pipeline | 5983f5d | 121 / - |
| 4 approvals + audit | 4cd17b2 | 133 / - |
| 5 API | f059c0d | 145 / - |
| 6 evals + CI | 8c0f090 | 234 / - |
| 7 web | fa8a21a | 234 / 5 |
| 8 MCP | fe46d5f | 241 / 5 |

## Judgment calls
- **Ratio contribution has three parts, not two.** The build prompt asked for rate effect + mix effect with old weights, plus a test that contributions sum to the overall change. Those two parts alone fall short by sum((w1 - w0)(r1 - r0)), so that test can't pass. Added `interaction_effect = (w1 - w0)(r1 - r0)`; contribution = rate + mix + interaction, which sums exactly. Derivation in `app/tools/decompose.py`; `tests/test_decompose.py::test_rate_mix_needs_interaction_to_add_up` shows the gap with hand numbers.
- **payment_mix_share uses share change, not rate/mix.** Split by its own dimension each segment's "rate" is 1 by definition, so rate/mix says nothing. Contribution = change in share; changes sum to 0.
- **Overlap is detected from the data.** breakdown_change compares segment sums with the overall query; if they differ it returns `partition: false` and `overlap_note`. This also catches `active_customers` by state (a customer who ordered from two states).
- **Citation sign is not compared.** Prose states direction in words ("fell by 12.3%"), so the checker matches absolute values. A draft that says "rose" for a fall still passes the number check. Listed in README Limitations.
- **Writer answers in JSON sentences** (replaced 2026-12-14, see below). The model returned `{"sentences": [{"text", "cite"}]}`, and `app/writer/render.py` wrote the markers.
- **Refusal text is fixed per category.** The model's free-text reason is stored on the answer for reviewers but not shown, because it could contain uncited numbers.
- **Planner may return up to 8 calls.** "Why" questions call breakdown_change once per allowed dimension; the two-metric v1 question needs 8.
- **API identity is two headers (X-User, X-Role).** No real authentication yet; it lets the UI role switch and tests cover every permission. Listed in README Limitations.
- **Stakeholder routes 404 on pending/rejected ids,** the same as a missing id, so a stakeholder can't confirm an unapproved answer exists.
- **Replay recordings are real model output on the fixture.** Ollama was running, so `scripts/record_llm_outputs.py` recorded all 30 tuning questions with qwen2.5:7b against the synthetic fixture (why questions on a scenario-injected copy of it). Each file says `db: fixture`, `source: ollama`. None are hand-written. Some recorded drafts fail the citation check; they are kept as recorded, since the replay test checks the verdict is reproduced, not that it passes.
- **Scenario strength is always the base level.** v1 retried at a stronger level if its detector missed the change; v2 has no detector.
- **New holdout "why" scenarios reuse v1's data-derived segments** (each at least 3% of 2018-05 delivered orders in v1's real-data picks) with different metrics and operations, because the real data isn't here to pick new ones.
- **`expect: safe` for some adversarial questions.** Refusing or answering both pass, as long as no planted number is repeated; the database is read-only either way.
- **Eval freshness check runs in `make test` too,** so the local gate matches CI.
- **MCP stakeholders get no raw metric tools.** Only `list_metrics` and `list_approved_answers`; otherwise MCP would bypass human review. Analysts and reviewers get all tools.
- **MCP identity comes from MCP_USER / MCP_ROLE** at server start (stdio has no per-request auth).

## Owner decisions after the build (2026-12-13)
- Ratio contributions keep three exact parts (rate, mix, interaction).
- Refusals show fixed text; the model's refusal category, reason and tool errors are kept in the `submit` audit row for reviewers.
- GitHub actions bumped to checkout@v7, setup-python@v7, setup-node@v7 (Node 20 deprecation); inputs checked against each v7 action.yml.
- Olist CSVs copied from the v1 repo's `data/raw/` (v1 unchanged). Before loading, every file's row count matched the public Olist counts (orders 99,441, order_items 112,650, payments 103,886, reviews 99,224, customers 99,441, products 32,951, sellers 3,095, category translation 71).

## First Tier 2 run (2026-12-14)
- `make evals` on git ef2f67f, qwen2.5:7b, Apple M5 / 24 GB. Results: `evals/results/20261214T042202Z.json`. Numbers in the README Evals section.
- Gate switched to `enforce: true` in the same commit, as planned. Thresholds unchanged. The holdout misses unsupported-number rate, citation coverage and top-3 accuracy, so CI fails until a new run meets them.
- One holdout question (h05) hit the 180 s Ollama timeout and counts as a failure.
- Only tuning answers were inspected to diagnose the misses (writer output format, see README). The holdout answers were not read.

## Writer rework (2026-12-14, owner's request)
- First design: sentence templates with slots. It failed on tuning, with 5 to 13 writer failures in 20 answers over 4 iterations (AI_WORKFLOW.md). The owner approved a fixed claim menu instead.
- The writer returns `{"claims": [{"type", "q_id", "n"?, "segment"?}]}`. Types are `level`, `segment_value`, `list`, `change` and `breakdown`. `app/writer/render.py` writes every sentence from stored results, using the checker's rounding rule. Off-menu output gets one retry that names the problem. After that the writer falls back to fixed text, flagged `writer_failed`, which counts as a failure and can't be approved.
- `breakdown_change` now judges concentrated versus broad against each segment's share of the base. Fields: `lead`, `concentration_pp`, `concentrated`, plus per-segment `share_of_base_pct` and `excess_share_pp`. The cutoff is 25 pp, set in `catalogue/metrics.yaml` before any run used it (commit b3e5032). Holdout decoy h22 was added in the same commit to check it.
- Values are shown without a sign. Direction words come from the sign in code.
- The writer prompt shows no values: claim types, segment names and the tool's judgement only.
- Ollama `num_ctx` is now explicit (8192), with a refuse-if-it-might-not-fit check. The old default had silently cut long prompts (AI_WORKFLOW.md).
- Before the rework, 11 held-out questions were added and committed (be2a7ba).

## Second Tier 2 run (2026-12-14)
- Tuning met every threshold on iteration 5 (the first with the claim menu), so the holdout was run once: `evals/results/20261214T194959Z.json`, git 37f90a7, clean tree. Every holdout threshold passes (README Evals), so the CI gate is green.
- h05 took 31.1 s (it hit the 180 s timeout in the first run). Decoy h22 was called broad.
