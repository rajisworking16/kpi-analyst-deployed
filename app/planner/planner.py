"""Planner: ask the LLM for a plan, parse it into a Plan or a Refusal."""

from __future__ import annotations

from dataclasses import dataclass

from app.catalogue import Catalogue
from app.llm.client import LLM
from app.planner.parse import parse_plan
from app.planner.prompt import build_planner_prompt
from app.planner.schema import Plan, Refusal


@dataclass(frozen=True)
class PlannerResult:
    outcome: Plan | Refusal
    raw: str
    latency_s: float


def plan(llm: LLM, catalogue: Catalogue, question: str, month: str) -> PlannerResult:
    system, user = build_planner_prompt(catalogue, question, month)
    response = llm.complete(system, user, json_mode=True)
    return PlannerResult(parse_plan(response.text), response.text, response.latency_s)
