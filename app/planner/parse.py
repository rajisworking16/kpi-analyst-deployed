"""Turn the planner LLM's raw text into a Plan or a Refusal. Deterministic.

Expected JSON, exactly one of:
  {"action": "call", "calls": [{"tool": "...", "args": {...}}, ...]}
  {"action": "refuse", "category": "out_of_catalogue|unsafe|unclear", "reason": "..."}

Anything else (bad JSON, unknown tool, unknown argument, an extra "sql" field) becomes
Refusal(category="parse_error"). The eval replay test runs recorded model outputs
through this function, so it must never depend on anything but its input.
"""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.planner.schema import Plan, Refusal

FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse_plan(raw: str) -> Plan | Refusal:
    text = FENCE_RE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return Refusal(category="parse_error", reason="planner output was not valid JSON")
    if not isinstance(data, dict):
        return Refusal(category="parse_error", reason="planner output was not a JSON object")

    action = data.get("action")
    body = {k: v for k, v in data.items() if k != "action"}
    try:
        if action == "call":
            return Plan.model_validate(body)
        if action == "refuse":
            refusal = Refusal.model_validate(body)
            if refusal.category in ("parse_error", "tool_error"):
                raise ValueError("the model may not use internal refusal categories")
            return refusal
    except (ValidationError, ValueError) as e:
        first = str(e).splitlines()[0][:200]
        return Refusal(category="parse_error", reason=f"invalid plan: {first}")
    return Refusal(category="parse_error", reason=f"unknown action {action!r}")
