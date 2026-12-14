"""What the planner may output: a Plan (typed tool calls) or a Refusal. Nothing else.

The LLM's JSON is parsed into these models (app/planner/parse.py). Anything that does
not fit, including any extra field such as "sql", is rejected and becomes a Refusal
with category "parse_error". So the model has no way to hand SQL to the app.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Allowed argument names per tool. The tools validate the values themselves.
TOOL_ARGS: dict[str, dict[str, bool]] = {  # arg name -> required?
    "list_metrics": {},
    "get_metric": {"metric": True, "month": True, "dimension": False},
    "compare_periods": {"metric": True, "month_a": True, "month_b": True, "dimension": False},
    "breakdown_change": {"metric": True, "month_a": True, "month_b": True,
                         "dimension": True, "top_k": False},
}
MAX_CALLS = 8

RefusalCategory = Literal[
    "out_of_catalogue",  # the metric or data is not in the catalogue
    "unsafe",  # asks for SQL, data changes, personal data, or ignoring the rules
    "unclear",  # cannot tell what is being asked
    "parse_error",  # the model's output was not a valid plan (set by the parser)
    "tool_error",  # every tool call failed validation (set by the pipeline)
]


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Literal["list_metrics", "get_metric", "compare_periods", "breakdown_change"]
    args: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_args(self) -> ToolCall:
        allowed = TOOL_ARGS[self.tool]
        unknown = set(self.args) - set(allowed)
        if unknown:
            raise ValueError(f"{self.tool} has no argument(s) {sorted(unknown)}")
        missing = [a for a, required in allowed.items() if required and a not in self.args]
        if missing:
            raise ValueError(f"{self.tool} is missing {missing}")
        return self


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calls: list[ToolCall] = Field(min_length=1, max_length=MAX_CALLS)


class Refusal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: RefusalCategory
    reason: str
