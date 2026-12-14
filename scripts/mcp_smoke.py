"""Scripted MCP check: start the real stdio server, list its tools, call two of them.

    python -m scripts.mcp_smoke                       # uses DUCKDB_PATH from .env
    python -m scripts.mcp_smoke --db tests/fixture.duckdb --month 2018-05

This is what an MCP client (Claude Desktop, an IDE) does: spawn `python -m
app.mcp_server.server` as a subprocess, talk JSON-RPC over stdin/stdout, list the
tools and call one. It exits non-zero if a tool is missing, a call fails, or the
get_metric result has no query_id to cite. tests/test_mcp_stdio.py runs it against
the CI fixture database.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

EXPECTED_TOOLS = {"list_metrics", "get_metric", "compare_periods", "breakdown_change",
                  "list_approved_answers"}


def _json(result) -> dict:
    """The tool's JSON result: structured content if present, else the text block."""
    if getattr(result, "structured_content", None):
        return result.structured_content
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    return json.loads(result.content[0].text)


async def smoke(db: Path | None, app_db: Path | None, month: str) -> list[str]:
    env = dict(os.environ, MCP_ROLE="analyst", MCP_USER="mcp-smoke")
    if db is not None:
        env["DUCKDB_PATH"] = str(db)
    if app_db is not None:
        env["APP_DB_PATH"] = str(app_db)
    params = StdioServerParameters(command=sys.executable,
                                   args=["-m", "app.mcp_server.server"], env=env,
                                   cwd=str(Path(__file__).resolve().parents[1]))
    lines = []
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        await s.initialize()
        names = {t.name for t in (await s.list_tools()).tools}
        lines.append(f"tools: {', '.join(sorted(names))}")
        missing = EXPECTED_TOOLS - names
        if missing:
            raise SystemExit(f"missing tools: {sorted(missing)}")

        metrics = _json(await s.call_tool("list_metrics", {}))
        lines.append(f"list_metrics: {len(metrics['result']['metrics'])} metrics")

        result = await s.call_tool("get_metric", {"metric": "revenue", "month": month})
        if getattr(result, "is_error", False) or getattr(result, "isError", False):
            raise SystemExit(f"get_metric failed: {result.content}")
        record = _json(result)
        if not record.get("query_id"):
            raise SystemExit(f"get_metric returned no query_id: {record}")
        lines.append(f"get_metric(revenue, {month}): value {record['result']['value']} "
                     f"[q:{record['query_id']}]")
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, help="DuckDB file (default: DUCKDB_PATH)")
    ap.add_argument("--app-db", type=Path, help="approvals/audit SQLite (default: APP_DB_PATH)")
    ap.add_argument("--month", default="2018-05")
    args = ap.parse_args()
    for line in asyncio.run(smoke(args.db, args.app_db, args.month)):
        print(line)
    print("MCP smoke check passed")


if __name__ == "__main__":
    main()
