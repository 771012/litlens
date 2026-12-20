# -*- coding: utf-8 -*-
"""LLM 响应缓存单元测试"""
import pytest
from unittest.mock import patch, MagicMock

import src.services.llm_cache as llm_cache
from src.services.llm_cache import (
    build_cache_key,
    get_cached_response,
    set_cached_response,
    record_hit,
    clear_cache,
    get_cache_stats,
)
from src.services import llm_client
from src.services.llm_client import chat_completion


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
    monkeypatch.setattr(llm_client, "LLM_CACHE_ENABLED", True)
    monkeypatch.setattr(llm_client, "LLM_CACHE_FLOWS", frozenset({"extraction", "comparison"}))


@pytest.fixture
def cache_db(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_cache, "DB_PATH", tmp_path / "cache.db")
    monkeypatch.setattr(llm_cache, "LLM_CACHE_TTL_SECONDS", 3600)
    clear_cache()
    yield
    clear_cache()


# === 缓存键 ===

def test_build_cache_key_deterministic(cache_db):
    msgs = [{"role": "user", "content": "hi"}]
    assert build_cache_key("m1", 0.1, msgs) == build_cache_key("m1", 0.1, msgs)


def test_build_cache_key_differs_on_message(cache_db):
    k1 = build_cache_key("m1", 0.1, [{"role": "user", "content": "a"}])
    k2 = build_cache_key("m1", 0.1, [{"role": "user", "content": "b"}])
    assert k1 != k2


def test_build_cache_key_differs_on_temperature(cache_db):
    k1 = build_cache_key("m1", 0.1, [{"role": "user", "content": "a"}])
    k2 = build_cache_key("m1", 0.2, [{"role": "user", "content": "a"}])
    assert k1 != k2


def test_build_cache_key_differs_on_model(cache_db):
    k1 = build_cache_key("m1", 0.1, [{"role": "user", "content": "a"}])
    k2 = build_cache_key("m2", 0.1, [{"role": "user", "content": "a"}])
    assert k1 != k2


def test_build_cache_key_differs_on_response_format(cache_db):
    msgs = [{"role": "user", "content": "a"}]
    k1 = build_cache_key("m1", 0.1, msgs, None)
    k2 = build_cache_key("m1", 0.1, msgs, {"type": "json_object"})
    assert k1 != k2


def test_build_cache_key_deterministic_with_response_format(cache_db):
    msgs = [{"role": "user", "content": "a"}]
    fmt = {"type": "json_object"}
    assert build_cache_key("m1", 0.1, msgs, fmt) == build_cache_key("m1", 0.1, msgs, fmt)


# === 存取与 TTL ===

def test_set_get_roundtrip(cache_db):
    key = build_cache_key("m", 0.1, [{"role": "user", "content": "q"}])
    set_cached_response(key, "m", "extraction", "resp", input_tokens=10, output_tokens=5)
    cached = get_cached_response(key)
    assert cached is not None
    assert cached["response"] == "resp"
    assert cached["est_input_tokens"] == 10
    assert cached["est_output_tokens"] == 5


def test_miss_returns_none(cache_db):
    assert get_cached_response("nonexistent-key") is None


def test_ttl_expiry(cache_db, monkeypatch):
    key = build_cache_key("m", 0.1, [{"role": "user", "content": "q"}])
    set_cached_response(key, "m", "extraction", "resp")
    monkeypatch.setattr(llm_cache, "LLM_CACHE_TTL_SECONDS", -1)
    assert get_cached_response(key) is None


def test_record_hit_and_stats(cache_db):
    key = build_cache_key("m", 0.1, [{"role": "user", "content": "q"}])
    set_cached_response(key, "m", "extraction", "resp", input_tokens=100, output_tokens=50)
    record_hit(key)
    stats = get_cache_stats()
    assert stats["rows"] == 1
    assert stats["total_hits"] == 1
    assert stats["total_tokens_saved"] == 150


def test_clear_cache(cache_db):
    key = build_cache_key("m", 0.1, [{"role": "user", "content": "q"}])
    set_cached_response(key, "m", "extraction", "resp")
    assert clear_cache() >= 1
    assert get_cached_response(key) is None


def test_get_cached_response_fails_open(tmp_path, monkeypatch):
    # DB 路径指向目录（非法文件），读取应 fail-open 返回 None 而非抛异常
    monkeypatch.setattr(llm_cache, "DB_PATH", tmp_path)
    assert get_cached_response("any-key") is None


# === chat_completion 集成 ===

def _fake_response(content="ok", prompt_tokens=3, completion_tokens=2):
    r = MagicMock()
    r.choices[0].message.content = content
    r.usage.prompt_tokens = prompt_tokens
    r.usage.completion_tokens = completion_tokens
    r.usage.total_tokens = prompt_tokens + completion_tokens
    return r


def test_chat_completion_caches_and_reuses(cache_db):
    msgs = [{"role": "user", "content": "compare these papers"}]
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch("src.services.llm_client.data_flow_monitor.record_llm"), \
         patch("src.services.llm_client.data_flow_monitor.record"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = _fake_response("report", 100, 80)

        out1 = chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
        assert out1 == "report"
        assert client.chat.completions.create.call_count == 1

        out2 = chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
        assert out2 == "report"
        assert client.chat.completions.create.call_count == 1  # 命中缓存，不再调 API


def test_chat_completion_general_flow_not_cached(cache_db):
    msgs = [{"role": "user", "content": "hello"}]
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch("src.services.llm_client.data_flow_monitor.record_llm"), \
         patch("src.services.llm_client.data_flow_monitor.record"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = _fake_response("hi", 3, 2)

        chat_completion(msgs, flow="general")
        chat_completion(msgs, flow="general")
        assert client.chat.completions.create.call_count == 2


def test_chat_completion_cache_disabled(cache_db, monkeypatch):
    monkeypatch.setattr(llm_client, "LLM_CACHE_ENABLED", False)
    msgs = [{"role": "user", "content": "compare"}]
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch("src.services.llm_client.data_flow_monitor.record_llm"), \
         patch("src.services.llm_client.data_flow_monitor.record"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = _fake_response("report", 100, 80)

        chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
        chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
        assert client.chat.completions.create.call_count == 2


def test_chat_completion_fails_open_when_cache_db_broken(cache_db, tmp_path, monkeypatch):
    # 缓存数据库损坏（路径为目录）时，业务调用不受影响，正常调 API
    monkeypatch.setattr(llm_cache, "DB_PATH", tmp_path)
    msgs = [{"role": "user", "content": "compare"}]
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch("src.services.llm_client.data_flow_monitor.record_llm"), \
         patch("src.services.llm_client.data_flow_monitor.record"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = _fake_response("report", 100, 80)

        out = chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
        assert out == "report"
        assert client.chat.completions.create.call_count == 1


# === 空响应不污染缓存 ===

def test_blank_response_not_cached(cache_db):
    """LLM 返回空白内容时不写缓存，下次请求重新调用 API"""
    msgs = [{"role": "user", "content": "compare these papers"}]
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch("src.services.llm_client.data_flow_monitor.record_llm"), \
         patch("src.services.llm_client.data_flow_monitor.record"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.side_effect = [
            _fake_response("   ", 10, 0),
            _fake_response("report", 100, 80),
        ]
        out1 = chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
        out2 = chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
    assert out1.strip() == ""
    assert out2 == "report"
    assert client.chat.completions.create.call_count == 2


def test_blank_cached_response_ignored(cache_db):
    """命中空白缓存时视为无效，清理后重新调用 API"""
    msgs = [{"role": "user", "content": "compare these papers"}]
    # 缓存键包含 base_url（区分同名模型的不同厂商），按生产同款公式构造
    _, base_url, model = llm_client._resolve_provider("comparison")
    key = build_cache_key(model, 0.2, msgs, base_url=base_url)
    set_cached_response(key, llm_client.COMPARISON_MODEL, "comparison", "   ")
    with patch("src.services.llm_client.monitor.record_llm_call"), \
         patch("src.services.llm_client.data_flow_monitor.record_llm"), \
         patch("src.services.llm_client.data_flow_monitor.record"), \
         patch.object(llm_client, "get_client") as mock_get_client:
        client = MagicMock()
        mock_get_client.return_value = client
        client.chat.completions.create.return_value = _fake_response("report", 100, 80)
        out = chat_completion(msgs, temperature=0.2, provider="comparison", flow="comparison")
    assert out == "report"
    assert client.chat.completions.create.call_count == 1
    assert get_cached_response(key)["response"] == "report"
