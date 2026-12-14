# AI_WORKFLOW.md

This repo was built with AI coding tools (Claude Code and Codex) and is being learned and rebuilt by hand by its owner. This file is the honest record of that.

## Tools used
| Tool | Used for |
|---|---|
| Claude Code | Built steps 1a to 8 (catalogue, tools, citations, planner/writer, approvals, API, evals + CI, web, MCP) from CLAUDE.md and the owner's decisions; see BUILD_LOG.md |
| Codex | [fill in] |

## Where AI helped
- [date] [module]: [what it produced]

## Where AI was wrong, and how it was caught
| Date | Module | What was wrong | How it was caught (test / eval / review) | Fix |
|---|---|---|---|---|
| 2026-12-13 | tests/test_tools.py | Claude built test SQL with f-strings (a month expression pasted into the query text) and silenced the warning with `# noqa: S608` instead of avoiding it | `make test` (ruff S608, then F541/E501 after a half-done rewrite) | Wrote the expression literally in the SQL strings; values stay bound with `?`; no `noqa` needed |
| 2026-12-13 | app/tools/records.py, app/writer | Claude made query ids look like `q_3fa9c2d1` and asked the writer for prose with `[q:<id>]` markers. qwen2.5:7b wrote `[q:q_...]` / `[q_...]` and put every marker at the end of the paragraph, so all numbers failed the citation check | A live Ollama run of "Why did revenue drop?" on the fixture (0 of 5 numbers supported) | Ids are now bare 8-hex (`[q:3fa9c2d1]`); the writer returns JSON sentences with a `cite` list and `app/writer/render.py` places each marker inside its sentence |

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
