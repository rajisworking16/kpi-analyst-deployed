"""MCP server (official Python SDK, mcp 2.x) over the same app/tools the API uses.

    make mcp        # stdio; role and user from MCP_ROLE / MCP_USER (default analyst/mcp)

Each MCP tool is a thin wrapper around ToolGateway (app/mcp_server/gateway.py), which
checks the role's permission and writes an audit row for every call. The LLM-facing
surface is the same typed tools as everywhere else: no SQL in, no SQL out except the
stored query text inside each record.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError

from app.approvals import ApprovalStore, PermissionDenied, Role
from app.config import Settings
from app.mcp_server.gateway import ToolGateway
from app.tools import ToolError

INSTRUCTIONS = (
    "Governed metrics for an e-commerce business. Use list_metrics first. Every result "
    "has a query_id; cite it as [q:<query_id>] next to any number you repeat. Numbers "
    "for stakeholders must go through human review, so stakeholders only see approved "
    "answers."
)


def _safely(fn: Callable[[], Any]) -> Any:
    """Turn expected failures into MCP tool errors, so the client sees the reason
    (anything else is a crash, and the SDK hides its text from the client)."""
    try:
        return fn()
    except (PermissionDenied, ToolError) as e:
        raise MCPToolError(str(e)) from e


def build_server(gateway: ToolGateway) -> MCPServer:
    server = MCPServer(name="kpi-analyst", instructions=INSTRUCTIONS)

    def run(tool: str, **args: Any) -> dict[str, Any]:
        return _safely(lambda: gateway.call(tool, args))

    @server.tool(description="List the catalogue's metrics, units and allowed dimensions.")
    def list_metrics() -> dict[str, Any]:
        return run("list_metrics")

    @server.tool(description="One metric for one month ('YYYY-MM'), optionally by dimension.")
    def get_metric(metric: str, month: str, dimension: str | None = None) -> dict[str, Any]:
        return run("get_metric", metric=metric, month=month, dimension=dimension)

    @server.tool(description="One metric in two months, with abs_change and pct_change.")
    def compare_periods(metric: str, month_a: str, month_b: str,
                        dimension: str | None = None) -> dict[str, Any]:
        return run("compare_periods", metric=metric, month_a=month_a, month_b=month_b,
                   dimension=dimension)

    @server.tool(description="Segments of one dimension ranked by contribution to a "
                             "metric's change between two months. Not causes.")
    def breakdown_change(metric: str, month_a: str, month_b: str, dimension: str,
                         top_k: int = 5) -> dict[str, Any]:
        return run("breakdown_change", metric=metric, month_a=month_a, month_b=month_b,
                   dimension=dimension, top_k=top_k)

    @server.tool(description="Answers a reviewer has approved, with their cited query ids.")
    def list_approved_answers() -> dict[str, Any]:
        return {"answers": _safely(gateway.approved_answers)}

    return server


def main() -> None:
    settings = Settings.from_env()
    gateway = ToolGateway(settings, ApprovalStore(settings.app_db_path),
                          user=os.getenv("MCP_USER", "mcp"),
                          role=Role(os.getenv("MCP_ROLE", "analyst")))
    build_server(gateway).run("stdio")


if __name__ == "__main__":
    main()
