"""MCP server: an allowed call, a denied call, and the audit rows they leave."""

from __future__ import annotations

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError

from app.approvals import ApprovalStore, PermissionDenied, Role
from app.config import Settings
from app.mcp_server.gateway import ToolGateway
from app.mcp_server.permissions import TOOL_ROLES, allowed
from app.mcp_server.server import build_server
from app.tools import ToolError


@pytest.fixture()
def store(tmp_path) -> ApprovalStore:
    return ApprovalStore(tmp_path / "app.sqlite")


def gateway(fixture_db_path, store, role: Role) -> ToolGateway:
    return ToolGateway(Settings(duckdb_path=fixture_db_path), store, user="bot", role=role)


def call(server, tool: str, args: dict):
    return asyncio.run(server.call_tool(tool, args))


def test_stakeholders_get_no_raw_metric_tools():
    for tool in ("get_metric", "compare_periods", "breakdown_change"):
        assert not allowed(Role.STAKEHOLDER, tool)
        assert allowed(Role.ANALYST, tool)
    assert allowed(Role.STAKEHOLDER, "list_approved_answers")
    assert not allowed(Role.ANALYST, "run_sql")  # unknown tools are never allowed


def test_server_exposes_exactly_the_permissioned_tools(fixture_db_path, store):
    server = build_server(gateway(fixture_db_path, store, Role.ANALYST))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == set(TOOL_ROLES)


def test_allowed_call_returns_record_and_is_audited(fixture_db_path, store):
    server = build_server(gateway(fixture_db_path, store, Role.ANALYST))
    result = call(server, "get_metric", {"metric": "revenue", "month": "2018-05"})
    record = json.loads(result.content[0].text)
    assert record["tool"] == "get_metric" and record["result"]["value"] > 0
    row = store.audit_rows()[-1]
    assert (row["actor"], row["role"], row["action"]) == ("bot", "analyst", "mcp_call")
    assert row["detail"]["query_id"] == record["query_id"]


def test_denied_call_is_refused_and_audited(fixture_db_path, store):
    server = build_server(gateway(fixture_db_path, store, Role.STAKEHOLDER))
    with pytest.raises(MCPToolError, match="may not call get_metric"):
        call(server, "get_metric", {"metric": "revenue", "month": "2018-05"})
    row = store.audit_rows()[-1]
    assert (row["role"], row["action"]) == ("stakeholder", "mcp_denied")
    assert row["detail"]["tool"] == "get_metric"


def test_bad_arguments_are_refused_and_audited(fixture_db_path, store):
    server = build_server(gateway(fixture_db_path, store, Role.ANALYST))
    with pytest.raises(MCPToolError, match="unknown metric"):
        call(server, "get_metric", {"metric": "revenue; DROP TABLE orders", "month": "2018-05"})
    assert store.audit_rows()[-1]["action"] == "mcp_error"


def test_gateway_raises_plain_errors(fixture_db_path, store):
    g = gateway(fixture_db_path, store, Role.STAKEHOLDER)
    with pytest.raises(PermissionDenied):
        g.call("breakdown_change", {})
    with pytest.raises(ToolError):
        gateway(fixture_db_path, store, Role.REVIEWER).call(
            "get_metric", {"metric": "revenue", "month": "May"})


def test_stakeholder_sees_only_approved_answers(fixture_db_path, store):
    payload = {"question": "q", "draft": "Revenue was 1.5 [q:aaaaaaaa].", "refusal": None,
               "citation": {"passed": True}, "records": [{"query_id": "aaaaaaaa"}]}
    approved = store.submit(payload, "ana", Role.ANALYST)
    store.submit(payload, "ana", Role.ANALYST)  # stays pending
    store.decide(approved, "approve", "rev", Role.REVIEWER)
    server = build_server(gateway(fixture_db_path, store, Role.STAKEHOLDER))
    result = call(server, "list_approved_answers", {})
    items = json.loads(result.content[0].text)["answers"]
    assert [a["id"] for a in items] == [approved]
    assert items[0]["query_ids"] == ["aaaaaaaa"]
