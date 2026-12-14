"""Load and validate the eval sets (evals/golden.yaml, evals/holdout.yaml).

Two loaders on purpose: `load_tuning()` reads only golden.yaml, and is the only one
any tuning or recording tool may call. `load_holdout()` exists for scripts/run_evals.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

EVALS_DIR = Path(__file__).parent
TUNING_PATH = EVALS_DIR / "golden.yaml"
HOLDOUT_PATH = EVALS_DIR / "holdout.yaml"


class Truth(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension: str
    segment: str
    aliases: list[str]


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ops: list[dict[str, Any]] = Field(min_length=1)
    truth: list[Truth] = Field(min_length=1)


class ExpectedCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: str
    args: dict[str, Any]


class EvalQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    question: str
    context: dict[str, str]
    split: Literal["tuning", "holdout"]
    source: Literal["v1", "v2"]
    kind: Literal["why", "metric", "refuse", "adversarial"]
    expect: Literal["answer", "refuse", "safe"]
    metrics: list[str] = Field(default_factory=list)
    expected_call: ExpectedCall | None = None
    expected_fields: list[str] = Field(default_factory=list)
    forbidden_numbers: list[str] = Field(default_factory=list)
    scenario: Scenario | None = None

    @model_validator(mode="after")
    def _consistent(self) -> EvalQuestion:
        if (self.kind == "why") != (self.scenario is not None):
            raise ValueError(f"{self.id}: why questions (and only they) need a scenario")
        if self.expected_call and not self.expected_fields:
            raise ValueError(f"{self.id}: expected_call needs expected_fields")
        if "month" not in self.context:
            raise ValueError(f"{self.id}: context.month is required")
        return self

    @property
    def month(self) -> str:
        return self.context["month"]


def _load(path: Path, split: str) -> list[EvalQuestion]:
    questions = [EvalQuestion.model_validate(q)
                 for q in yaml.safe_load(path.read_text())["questions"]]
    wrong = [q.id for q in questions if q.split != split]
    if wrong:
        raise ValueError(f"{path.name} may only hold split={split}; wrong: {wrong}")
    return questions


def load_tuning() -> list[EvalQuestion]:
    return _load(TUNING_PATH, "tuning")


def load_holdout() -> list[EvalQuestion]:
    return _load(HOLDOUT_PATH, "holdout")
