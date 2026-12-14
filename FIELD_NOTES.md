# Field notes: hardening for a v2

**None of this is built.** These are notes on what a real team rollout would need,
written while building v1. The system is built, awaiting live run. Each section says
what exists today, then what v2 should add.

## Authentication and authorization
**Today:** the API trusts the `X-User` and `X-Role` headers (`app/api/deps.py`). A
request with no headers is an anonymous stakeholder. The UI has a role switch, not a
login. The MCP server takes its role from the `MCP_ROLE` environment variable. Role
checks themselves are real and tested (`tests/test_api.py`, `tests/test_mcp.py`), and
the four-eyes rule is enforced in the state machine (`app/approvals/states.py`).

**v2:**
- Put the API behind the team's identity provider (OIDC/SAML via a reverse proxy, or
  FastAPI middleware that validates a signed token). Take the user and role from the
  token's claims, never from a client-set header.
- Map roles from IdP groups, so that granting reviewer rights is an admin action that
  leaves a record.
- Reject anonymous requests everywhere except `/api/health`.
- For MCP, run one server process per user with the role fixed by whoever launches
  it, or move to an authenticated transport (streamable HTTP with tokens).

## Rate limits and cost control
**Today:** none. Each `/api/ask` call runs one planner call and up to two writer calls
against the local model. The model timeout is `LLM_TIMEOUT_S` (default 180 s).

**v2:**
- Per-user limits on `/api/ask` (for example a token bucket keyed on the authenticated
  user) and a global limit on concurrent model calls. A 7B model on one machine
  serves one request at a time well.
- A queue with a visible position, instead of long-held HTTP requests.
- A cap on question length already exists (500 characters, `AskBody`). Keep it.
- If a hosted model is ever enabled, add a daily spend cap. The rule that client data
  never goes to a remote model without `ALLOW_REMOTE_LLM=true` stays.

## Logging and audit
**Today:** every submit, approve, reject, denied action and MCP tool call writes a row
to the audit log (SQLite, `app/approvals/store.py`). The stored answer keeps the raw
model outputs, the query records and the citation report. There is no structured
application log and no request id.

**v2:**
- Structured JSON logs with a request id carried from the API into the planner,
  writer and tool calls, plus latency per stage.
- Ship the audit log to append-only storage, so a database admin can't edit it
  quietly.
- Redaction: questions can contain names. Decide what is logged in full and set a
  retention period.
- Alerts on the signals that matter here: citation-check failures (should be zero,
  because code writes every number), writer failures, refusal rate, model latency.

## Error handling
**Today:** a missing database or an unreachable model is a 503 with a message. Wrong
roles are 403, unknown answers 404, and disallowed transitions 409 (the denial is
still audited). Invalid model output becomes a fixed refusal or the fixed "couldn't
phrase" text, never a half-answer. Post-generation verification removes any sentence
it can't trace to a result (`app/citations/verify.py`).

**v2:**
- Retries with backoff for transient model errors, separate from the single
  "your output was invalid" retry the writer already does.
- A circuit breaker when the model is down, so the UI says so at once.
- A user-facing error catalogue (stable codes), so the UI doesn't show raw messages.
- Timeouts per stage, not only per HTTP call.

## Deployment
**Today:** local only. `make dev` runs uvicorn with `--reload` and the Vite dev server.
CORS allows the dev origins only. The approvals database is a local SQLite file.
There is no container image, no TLS and no backup.

**v2:**
- One container for the API, with the built UI (`web/dist`) served as static files
  behind the same origin, so CORS isn't needed.
- The model server on its own host with a GPU, reachable only from the API.
- Postgres (or SQLite on a backed-up volume) for approvals and audit, with migrations.
- The DuckDB file refreshed by a scheduled load job and mounted read-only. Record
  the data's as-of date on every answer.
- TLS at the proxy, secrets from the platform's secret store (never `.env` in an
  image).
- Before a live team's data is loaded: rerun `make evals` on that data, because every
  measured number so far comes from the public Olist set.
