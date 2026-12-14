"""The only way the app talks to an LLM (hard rule 1).

  * Ollama (local, default): POST {OLLAMA_URL}/api/chat
  * Groq (remote, free tier, optional): used only if LLM_PROVIDER=groq AND
    GROQ_API_KEY is set, and only if the rule 9 guard (app/llm/guard.py) allows it.

No other provider exists here. Everything works with Ollama alone.
Calls use temperature 0 and a fixed seed so runs are as repeatable as the model allows.

Context window: Ollama's default context (4096 tokens here) silently drops part of a
longer prompt; the model then answers without its instructions. So every Ollama call
sets `num_ctx` (LLM_NUM_CTX) explicitly, and a prompt that might not fit is refused
with LLMUnavailable instead of being sent and cut. The size check is a cautious
estimate (CHARS_PER_TOKEN), not a tokenizer. Output is capped at LLM_MAX_TOKENS.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import Settings
from app.llm.guard import check_provider_allowed

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
SEED = 42
CHARS_PER_TOKEN = 2.0  # cautious: a measured JSON-heavy writer prompt was 2.36 chars/token


def check_fits(system: str, user: str, num_ctx: int, max_tokens: int) -> None:
    """Raise LLMUnavailable if the prompt plus the reply might not fit the context."""
    estimate = int((len(system) + len(user)) / CHARS_PER_TOKEN)
    if estimate + max_tokens > num_ctx:
        raise LLMUnavailable(
            f"prompt too long: about {estimate} tokens + {max_tokens} for the reply > "
            f"num_ctx {num_ctx}. Raise LLM_NUM_CTX or send less.")


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    provider: str
    latency_s: float


class LLM(Protocol):
    """Anything with this method can stand in for a model (tests use fakes)."""

    model: str

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse: ...


class LLMUnavailable(RuntimeError):
    """The model server could not be reached or returned an error."""


class OllamaLLM:
    provider = "ollama"

    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        self.model = settings.llm_model
        self._url = settings.ollama_url.rstrip("/") + "/api/chat"
        self._http = http or httpx.Client(timeout=settings.llm_timeout_s)
        self._num_ctx = settings.llm_num_ctx
        self._max_tokens = settings.llm_max_tokens

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse:
        check_fits(system, user, self._num_ctx, self._max_tokens)
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": 0, "seed": SEED, "num_ctx": self._num_ctx,
                        "num_predict": self._max_tokens},
        }
        if json_mode:
            body["format"] = "json"
        start = time.perf_counter()
        try:
            resp = self._http.post(self._url, json=body)
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise LLMUnavailable(f"Ollama call failed: {e}") from e
        text = resp.json()["message"]["content"]
        return LLMResponse(text, self.model, self.provider, time.perf_counter() - start)


class GroqLLM:
    provider = "groq"

    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        if not settings.groq_api_key:
            raise LLMUnavailable("LLM_PROVIDER=groq needs GROQ_API_KEY in .env")
        self.model = settings.groq_model
        self._key = settings.groq_api_key
        self._http = http or httpx.Client(timeout=settings.llm_timeout_s)

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0,
            "seed": SEED,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        start = time.perf_counter()
        try:
            resp = self._http.post(GROQ_URL, json=body,
                                   headers={"Authorization": f"Bearer {self._key}"})
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise LLMUnavailable(f"Groq call failed: {e}") from e
        text = resp.json()["choices"][0]["message"]["content"]
        return LLMResponse(text, self.model, self.provider, time.perf_counter() - start)


def make_llm(settings: Settings) -> LLM:
    """Build the configured client. Applies the rule 9 guard first."""
    check_provider_allowed(settings)
    if settings.llm_provider == "ollama":
        return OllamaLLM(settings)
    if settings.llm_provider == "groq":
        return GroqLLM(settings)
    raise ValueError(f"unknown LLM_PROVIDER {settings.llm_provider!r}; use ollama or groq")
