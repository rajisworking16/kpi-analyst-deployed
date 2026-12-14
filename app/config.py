"""Settings read from the environment (and .env, which is gitignored).

One frozen dataclass so every module sees the same values. `.env.example` lists every
variable with its default.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _bool(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "ollama"  # "ollama" (default, local) or "groq" (remote, optional)
    llm_model: str = "qwen2.5:7b"
    ollama_url: str = "http://localhost:11434"
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"
    allow_remote_llm: bool = False
    data_source: str = "olist"  # "olist" (public data) or anything else (a team's data)
    duckdb_path: Path = Path("data/olist.duckdb")
    app_db_path: Path = Path("data/app.sqlite")
    llm_timeout_s: float = 180.0
    llm_num_ctx: int = 8192  # Ollama context window in tokens; set explicitly, see client.py
    llm_max_tokens: int = 1024  # cap on tokens the model may generate per call

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv(override=False)
        env = os.environ
        return cls(
            llm_provider=env.get("LLM_PROVIDER", cls.llm_provider).strip().lower(),
            llm_model=env.get("LLM_MODEL", cls.llm_model),
            ollama_url=env.get("OLLAMA_URL", cls.ollama_url),
            groq_api_key=env.get("GROQ_API_KEY", ""),
            groq_model=env.get("GROQ_MODEL", cls.groq_model),
            allow_remote_llm=_bool(env.get("ALLOW_REMOTE_LLM")),
            data_source=env.get("DATA_SOURCE", cls.data_source).strip().lower(),
            duckdb_path=Path(env.get("DUCKDB_PATH", str(cls.duckdb_path))),
            app_db_path=Path(env.get("APP_DB_PATH", str(cls.app_db_path))),
            llm_timeout_s=float(env.get("LLM_TIMEOUT_S", cls.llm_timeout_s)),
            llm_num_ctx=int(env.get("LLM_NUM_CTX", cls.llm_num_ctx)),
            llm_max_tokens=int(env.get("LLM_MAX_TOKENS", cls.llm_max_tokens)),
        )
