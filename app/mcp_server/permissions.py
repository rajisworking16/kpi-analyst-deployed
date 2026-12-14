"""Which role may call which MCP tool.

Why stakeholders get no raw metric tools: in this system a number reaches a stakeholder
only after a reviewer approves it. Giving stakeholders get_metric over MCP would skip
that step, so they get the catalogue and approved answers only.
"""

from __future__ import annotations

from app.approvals import Role

TOOL_ROLES: dict[str, frozenset[Role]] = {
    "list_metrics": frozenset({Role.ANALYST, Role.REVIEWER, Role.STAKEHOLDER}),
    "get_metric": frozenset({Role.ANALYST, Role.REVIEWER}),
    "compare_periods": frozenset({Role.ANALYST, Role.REVIEWER}),
    "breakdown_change": frozenset({Role.ANALYST, Role.REVIEWER}),
    "list_approved_answers": frozenset({Role.ANALYST, Role.REVIEWER, Role.STAKEHOLDER}),
}


def allowed(role: Role, tool: str) -> bool:
    return role in TOOL_ROLES.get(tool, frozenset())
