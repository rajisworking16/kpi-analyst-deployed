"""LLM access: Ollama by default, Groq optional, guarded by hard rule 9."""

from app.llm.client import LLM, LLMResponse, LLMUnavailable, make_llm
from app.llm.guard import RemoteLLMRefused, check_provider_allowed

__all__ = ["LLM", "LLMResponse", "LLMUnavailable", "RemoteLLMRefused",
           "check_provider_allowed", "make_llm"]
