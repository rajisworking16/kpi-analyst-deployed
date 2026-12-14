"""The permission and audit layer between MCP clients and app/tools.

Every call, allowed or not, writes one audit row to the same audit_log table the
approvals use (app/approvals/store.py):
  mcp_call     allowed and succeeded (detail: tool, args, query_id)
  mcp_denied   the role may not use this tool
  mcp_error    allowed, but the tool refused the arguments (ToolError)

Plain Python with no MCP types, so it is tested directly; app/mcp_server/server.py
only wraps it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.approvals import ApprovalStore, PermissionDenied, Role, Status
from app.catalogue import load_catalogue
from app.config import Settings
from app.db.connect import connect_read_only
from app.mcp_server.permissions import allowed
from app.tools import TOOLS, ToolContext, ToolError, list_metrics


@dataclass
class ToolGateway:
    settings: Settings
    store: ApprovalStore
    user: str
    role: Role

    def _deny_if_not_allowed(self, tool: str, args: dict[str, Any]) -> None:
        if not allowed(self.role, tool):
            self.store.audit(self.user, self.role, "mcp_denied", {"tool": tool, "args": args})
            raise PermissionDenied(f"role {self.role} may not call {tool}")

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Run a catalogue tool and return its QueryRecord as a dict."""
        self._deny_if_not_allowed(tool, args)
        if tool == "list_metrics":
            record = list_metrics(ToolContext(con=None, catalogue=load_catalogue()))
        else:
            con = connect_read_only(self.settings.duckdb_path)
            try:
                record = TOOLS[tool](ToolContext(con, load_catalogue()), **args)
            except ToolError as e:
                self.store.audit(self.user, self.role, "mcp_error",
                                 {"tool": tool, "args": args, "error": str(e)})
                raise
            finally:
                con.close()
        self.store.audit(self.user, self.role, "mcp_call",
                         {"tool": tool, "args": args, "query_id": record.query_id})
        return record.model_dump()

    def approved_answers(self) -> list[dict[str, Any]]:
        """Approved answers only (text, approver, cited query ids)."""
        self._deny_if_not_allowed("list_approved_answers", {})
        rows = self.store.list_answers(Status.APPROVED)
        self.store.audit(self.user, self.role, "mcp_call",
                         {"tool": "list_approved_answers", "count": len(rows)})
        return [{"id": r["id"], "question": r["question"], "answer": r["payload"]["draft"],
                 "approved_by": r["decided_by"], "approved_at": r["decided_at"],
                 "query_ids": [q["query_id"] for q in r["payload"]["records"]]}
                for r in rows]
