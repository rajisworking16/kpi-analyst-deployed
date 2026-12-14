# AI_WORKFLOW.md

This repo was built with AI coding tools (Claude Code and Codex) and is being learned and rebuilt by hand by its owner. This file is the honest record of that.

## Tools used
| Tool | Used for |
|---|---|
| Claude Code | [fill in] |
| Codex | [fill in] |

## Where AI helped
- [date] [module]: [what it produced]

## Where AI was wrong, and how it was caught
| Date | Module | What was wrong | How it was caught (test / eval / review) | Fix |
|---|---|---|---|---|
| 2026-12-13 | tests/test_tools.py | Claude built test SQL with f-strings (a month expression pasted into the query text) and silenced the warning with `# noqa: S608` instead of avoiding it | `make test` (ruff S608, then F541/E501 after a half-done rewrite) | Wrote the expression literally in the SQL strings; values stay bound with `?`; no `noqa` needed |

## What I rebuilt by hand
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
- [fill in honestly]
