"""The real MCP server over stdio (a subprocess), on the fixture DB: list tools, call one."""

from __future__ import annotations

import subprocess
import sys


def test_stdio_server_lists_tools_and_answers_a_call(fixture_db_path, tmp_path):
    out = subprocess.run(
        [sys.executable, "-m", "scripts.mcp_smoke", "--db", str(fixture_db_path),
         "--app-db", str(tmp_path / "app.sqlite")],
        capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    assert "tools: breakdown_change, compare_periods, get_metric" in out.stdout
    assert "get_metric(revenue, 2018-05): value" in out.stdout and "[q:" in out.stdout
    assert "MCP smoke check passed" in out.stdout
