"""LLM client and the hard rule 9 guard. No real model is called."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.llm import LLMUnavailable, RemoteLLMRefused, check_provider_allowed, make_llm
from app.llm.client import GroqLLM, OllamaLLM


def test_ollama_is_always_allowed():
    check_provider_allowed(Settings(llm_provider="ollama", data_source="client_x"))


def test_groq_allowed_with_olist_data():
    check_provider_allowed(Settings(llm_provider="groq", data_source="olist"))


def test_groq_refused_with_client_data():
    with pytest.raises(RemoteLLMRefused, match="rule 9"):
        check_provider_allowed(Settings(llm_provider="groq", data_source="acme"))


def test_groq_allowed_with_client_data_only_when_explicitly_set():
    check_provider_allowed(Settings(llm_provider="groq", data_source="acme",
                                    allow_remote_llm=True))


def test_make_llm_applies_guard_before_building():
    with pytest.raises(RemoteLLMRefused):
        make_llm(Settings(llm_provider="groq", groq_api_key="k", data_source="acme"))


def test_groq_needs_a_key():
    with pytest.raises(LLMUnavailable, match="GROQ_API_KEY"):
        make_llm(Settings(llm_provider="groq", groq_api_key=""))


def test_default_settings_use_local_ollama():
    llm = make_llm(Settings())
    assert isinstance(llm, OllamaLLM) and llm.model == "qwen2.5:7b"


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "GROQ")
    monkeypatch.setenv("ALLOW_REMOTE_LLM", "true")
    monkeypatch.setenv("DATA_SOURCE", "acme")
    s = Settings.from_env()
    assert (s.llm_provider, s.allow_remote_llm, s.data_source) == ("groq", True, "acme")


def test_ollama_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": '{"ok": 1}'}})

    llm = OllamaLLM(Settings(), http=httpx.Client(transport=httpx.MockTransport(handler)))
    out = llm.complete("sys", "user", json_mode=True)
    assert out.text == '{"ok": 1}' and out.provider == "ollama"
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["format"] == "json"
    assert seen["body"]["options"]["temperature"] == 0
    assert seen["body"]["options"]["num_ctx"] == Settings().llm_num_ctx  # never Ollama's default
    assert seen["body"]["options"]["num_predict"] == Settings().llm_max_tokens


def test_prompt_that_might_not_fit_is_refused_not_cut():
    calls = []
    llm = OllamaLLM(Settings(llm_num_ctx=1000, llm_max_tokens=200),
                    http=httpx.Client(transport=httpx.MockTransport(
                        lambda r: calls.append(r) or httpx.Response(200))))
    with pytest.raises(LLMUnavailable, match="prompt too long"):
        llm.complete("s" * 1000, "u" * 1000)
    assert calls == []  # nothing was sent


def test_ollama_error_becomes_llm_unavailable():
    transport = httpx.MockTransport(lambda r: httpx.Response(500))
    llm = OllamaLLM(Settings(), http=httpx.Client(transport=transport))
    with pytest.raises(LLMUnavailable):
        llm.complete("s", "u")


def test_groq_sends_bearer_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    llm = GroqLLM(Settings(llm_provider="groq", groq_api_key="secret"),
                  http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert llm.complete("s", "u").text == "hi" and seen["auth"] == "Bearer secret"
