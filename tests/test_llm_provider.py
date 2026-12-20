# -*- coding: utf-8 -*-
"""llm_client provider 路由测试"""
import pytest
from unittest.mock import patch, MagicMock

from src.services import llm_client
from src.services.llm_client import get_client, chat_completion


@pytest.fixture(autouse=True)
def env_providers(monkeypatch):
    monkeypatch.setattr(llm_client, "LLM_API_KEY", "llm-key")
    monkeypatch.setattr(llm_client, "LLM_BASE_URL", "https://llm.example/v1")
    monkeypatch.setattr(llm_client, "LLM_MODEL", "llm-model")
    monkeypatch.setattr(llm_client, "EXTRACTION_API_KEY", "")
    monkeypatch.setattr(llm_client, "EXTRACTION_BASE_URL", "")
    monkeypatch.setattr(llm_client, "EXTRACTION_MODEL", "qwen3.7-plus")
    monkeypatch.setattr(llm_client, "COMPARISON_API_KEY", "qwen-key")
    monkeypatch.setattr(llm_client, "COMPARISON_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    monkeypatch.setattr(llm_client, "COMPARISON_MODEL", "qwen3.7-plus")


def test_get_client_default_uses_llm(env_providers):
    with patch.object(llm_client.OpenAI, "__init__", return_value=None) as mock_init:
        get_client()
    _, kwargs = mock_init.call_args
    assert kwargs["api_key"] == "llm-key"
    assert kwargs["base_url"] == "https://llm.example/v1"


def test_get_client_extraction_falls_back(env_providers):
    with patch.object(llm_client.OpenAI, "__init__", return_value=None) as mock_init:
        get_client(provider="extraction")
    _, kwargs = mock_init.call_args
    assert kwargs["api_key"] == "llm-key"
    assert kwargs["base_url"] == "https://llm.example/v1"


def test_get_client_comparison_uses_qwen(env_providers):
    with patch.object(llm_client.OpenAI, "__init__", return_value=None) as mock_init:
        get_client(provider="comparison")
    _, kwargs = mock_init.call_args
    assert kwargs["api_key"] == "qwen-key"
    assert kwargs["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"


def test_get_client_comparison_falls_back(env_providers, monkeypatch):
    monkeypatch.setattr(llm_client, "COMPARISON_API_KEY", "")
    monkeypatch.setattr(llm_client, "COMPARISON_BASE_URL", "")
    with patch.object(llm_client.OpenAI, "__init__", return_value=None) as mock_init:
        get_client(provider="comparison")
    _, kwargs = mock_init.call_args
    assert kwargs["api_key"] == "llm-key"
    assert kwargs["base_url"] == "https://llm.example/v1"


def test_chat_completion_uses_comparison_model(env_providers):
    fake_response = MagicMock()
    fake_response.choices[0].message.content = "ok"
    fake_response.usage.total_tokens = 10
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = fake_response
        chat_completion([{"role": "user", "content": "hi"}], provider="comparison")
    _, kwargs = client.chat.completions.create.call_args
    assert kwargs["model"] == "qwen3.7-plus"


def test_chat_completion_default_uses_llm_model(env_providers):
    fake_response = MagicMock()
    fake_response.choices[0].message.content = "ok"
    fake_response.usage.total_tokens = 10
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = fake_response
        chat_completion([{"role": "user", "content": "hi"}])
    _, kwargs = client.chat.completions.create.call_args
    assert kwargs["model"] == "llm-model"
def test_chat_completion_retries_then_succeeds(env_providers):
    from openai import RateLimitError
    fake_response = MagicMock()
    fake_response.choices[0].message.content = "ok"
    fake_response.usage.total_tokens = 10
    calls = {"n": 0}

    def fake_create(**kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RateLimitError("rate limited", response=MagicMock(status_code=429, headers={}), body=None)
        return fake_response

    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch.object(llm_client, "get_client") as mock_get_client, \
         patch.object(llm_client.time, "sleep") as mock_sleep:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.side_effect = fake_create
        out = chat_completion([{"role": "user", "content": "hi"}])
    assert out == "ok"
    assert calls["n"] == 3
    assert mock_sleep.call_count == 2


def test_chat_completion_non_retryable_raises_immediately(env_providers):
    from openai import BadRequestError
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch.object(llm_client, "get_client") as mock_get_client, \
         patch.object(llm_client.time, "sleep") as mock_sleep:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.side_effect = BadRequestError(
            "bad request", response=MagicMock(status_code=400, headers={}), body=None
        )
        try:
            chat_completion([{"role": "user", "content": "hi"}])
            raised = False
        except BadRequestError:
            raised = True
    assert raised
    assert mock_sleep.call_count == 0
    assert client.chat.completions.create.call_count == 1


def test_chat_completion_passes_response_format(env_providers):
    fake_response = MagicMock()
    fake_response.choices[0].message.content = '{"ok": true}'
    fake_response.usage.total_tokens = 10
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = fake_response
        chat_completion(
            [{"role": "user", "content": "hi"}],
            response_format={"type": "json_object"},
        )
    _, kwargs = client.chat.completions.create.call_args
    assert kwargs["response_format"] == {"type": "json_object"}


def test_chat_completion_omits_response_format_by_default(env_providers):
    fake_response = MagicMock()
    fake_response.choices[0].message.content = "ok"
    fake_response.usage.total_tokens = 10
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = fake_response
        chat_completion([{"role": "user", "content": "hi"}])
    _, kwargs = client.chat.completions.create.call_args
    assert "response_format" not in kwargs
