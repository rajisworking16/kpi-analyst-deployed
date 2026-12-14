"""Hard rule 9: real client data stays on this machine.

A remote model (Groq, or any other hosted model) sends prompts and query results off
the machine. That is allowed only while the data is the public Olist set
(DATA_SOURCE=olist). With any other data source, a remote provider is refused unless
ALLOW_REMOTE_LLM=true is set on purpose.
"""

from __future__ import annotations

from app.config import Settings

LOCAL_PROVIDERS = frozenset({"ollama"})
PUBLIC_DATA_SOURCES = frozenset({"olist"})


class RemoteLLMRefused(RuntimeError):
    """A remote LLM was asked for while non-public data is loaded."""


def check_provider_allowed(settings: Settings) -> None:
    """Raise RemoteLLMRefused if this provider may not see this data."""
    if settings.llm_provider in LOCAL_PROVIDERS:
        return
    if settings.data_source in PUBLIC_DATA_SOURCES:
        return
    if settings.allow_remote_llm:
        return
    raise RemoteLLMRefused(
        f"LLM_PROVIDER={settings.llm_provider} is remote and DATA_SOURCE="
        f"{settings.data_source} is not public data. Use Ollama, or set "
        "ALLOW_REMOTE_LLM=true on purpose (hard rule 9)."
    )
