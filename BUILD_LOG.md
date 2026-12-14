# BUILD_LOG.md

One line per build step: step, commit, tests passing at that commit. A step's line is
added in the next commit, because a commit can't contain its own hash.

| Step | Commit | Tests (pytest / vitest) |
|---|---|---|
| 1a schema, loader, fixture | fb8127b | 11 / - |
| 1b catalogue + tools | 348133c | 53 / - |

## Judgment calls
- **Ratio contribution has three parts, not two.** The build prompt asked for rate effect + mix effect with old weights, plus a test that contributions sum to the overall change. Those two parts alone fall short by sum((w1 - w0)(r1 - r0)), so that test can't pass. Added `interaction_effect = (w1 - w0)(r1 - r0)`; contribution = rate + mix + interaction, which sums exactly. Derivation in `app/tools/decompose.py`; `tests/test_decompose.py::test_rate_mix_needs_interaction_to_add_up` shows the gap with hand numbers.
- **payment_mix_share uses share change, not rate/mix.** Split by its own dimension each segment's "rate" is 1 by definition, so rate/mix says nothing. Contribution = change in share; changes sum to 0.
- **Overlap is detected from the data.** breakdown_change compares segment sums with the overall query; if they differ it returns `partition: false` and `overlap_note`. This also catches `active_customers` by state (a customer who ordered from two states).
- **Citation sign is not compared.** Prose states direction in words ("fell by 12.3%"), so the checker matches absolute values. A draft that says "rose" for a fall still passes the number check. Listed in README Limitations.
