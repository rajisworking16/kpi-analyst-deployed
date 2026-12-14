"""Stand-in LLMs for tests and eval replay. They return given text; no model runs.

  ScriptedLLM  returns the given replies in order (one per call)
"""

from __future__ import annotations

from app.llm.client import LLMResponse


class ScriptedLLM:
    provider = "scripted"

    def __init__(self, replies: list[str], model: str = "scripted"):
        self.model = model
        self._replies = list(replies)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse:
        self.calls.append((system, user))
        if not self._replies:
            raise RuntimeError("ScriptedLLM ran out of replies")
        return LLMResponse(self._replies.pop(0), self.model, self.provider, 0.0)
