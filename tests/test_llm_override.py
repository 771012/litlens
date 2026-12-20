# -*- coding: utf-8 -*-
"""BYOK（用户自带 LLM 配置）测试。

覆盖四层：
1. 解析与校验（含 SSRF 防线：私网 / 回环 / 链路本地地址必须被拒）；
2. 请求级上下文（生效范围、退出还原、不跨请求泄漏）；
3. LLM 客户端接线（override 优先于服务端配置，模型缺省回退）；
4. HTTP 中间件（合法配置透传，非法配置 400）。
"""
import os

import pytest

from src.services import llm_client
from src.services import llm_override as ov_mod
from src.services.llm_override import (
    LLMOverride,
    LLMOverrideError,
    get_current_override,
    parse_override,
    use_override,
)

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


# ══════════════════════════════════════════════════════════════
# 1. 解析与校验
# ══════════════════════════════════════════════════════════════


def test_all_empty_means_no_override():
    assert parse_override(None, None, None) is None
    assert parse_override("", "  ", "") is None


def test_requires_api_key():
    with pytest.raises(LLMOverrideError, match="缺少 API Key"):
        parse_override("", "https://api.openai.com/v1", "gpt-4o-mini")


def test_requires_base_url():
    with pytest.raises(LLMOverrideError, match="缺少 base_url"):
        parse_override("sk-abc", "", "gpt-4o-mini")


def test_valid_override_is_normalized():
    ov = parse_override("  sk-abc  ", " https://api.moonshot.cn/v1/ ", " moonshot-v1-8k ")
    assert ov == LLMOverride(
        api_key="sk-abc",
        base_url="https://api.moonshot.cn/v1",
        model="moonshot-v1-8k",
    )


def test_model_is_optional():
    ov = parse_override("sk-abc", "https://api.openai.com/v1", None)
    assert ov.model == ""


def test_embedding_model_is_optional_and_parsed():
    ov = parse_override("sk-abc", "https://api.openai.com/v1", "gpt-4o-mini",
                        "text-embedding-3-small")
    assert ov.embedding_model == "text-embedding-3-small"


def test_embedding_model_alone_still_requires_key():
    """只填向量模型不算有效配置，仍需 key + base_url。"""
    with pytest.raises(LLMOverrideError, match="缺少 API Key"):
        parse_override(None, None, None, "text-embedding-3-small")


def test_rejects_illegal_embedding_model_name():
    with pytest.raises(LLMOverrideError, match="向量模型"):
        parse_override("sk-abc", "https://api.openai.com/v1", None, "bad name;rm")


def test_embedding_function_uses_byok_override(monkeypatch):
    """上传/检索必须用用户自己的 key，否则开源版没有服务端密钥就无法建索引。"""
    from src.services import vector_store

    captured = {}

    class _FakeEmb:
        def __init__(self, api_key, base_url, model):
            captured.update(api_key=api_key, base_url=base_url, model=model)

    monkeypatch.setattr(vector_store, "OpenAICompatibleEmbeddingFunction", _FakeEmb)
    ov = LLMOverride("user-key", "https://api.openai.com/v1", "gpt-4o-mini",
                     "text-embedding-3-small")
    with use_override(ov):
        vector_store.get_embedding_function()

    assert captured["api_key"] == "user-key"
    assert captured["base_url"] == "https://api.openai.com/v1"
    assert captured["model"] == "text-embedding-3-small"


def test_embedding_function_falls_back_to_server_config(monkeypatch):
    from src.services import vector_store

    captured = {}

    class _FakeEmb:
        def __init__(self, api_key, base_url, model):
            captured.update(api_key=api_key, model=model)

    monkeypatch.setattr(vector_store, "OpenAICompatibleEmbeddingFunction", _FakeEmb)
    monkeypatch.setattr(vector_store, "EMBEDDING_API_KEY", "server-key")
    monkeypatch.setattr(vector_store, "EMBEDDING_MODEL", "text-embedding-v3")
    # 无 BYOK 上下文
    assert get_current_override() is None
    vector_store.get_embedding_function()
    assert captured["api_key"] == "server-key"
    assert captured["model"] == "text-embedding-v3"


@pytest.mark.parametrize("url", [
    "ftp://api.openai.com/v1",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "api.openai.com/v1",
])
def test_rejects_non_http_scheme(url):
    with pytest.raises(LLMOverrideError, match="http"):
        parse_override("sk-abc", url, None)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/v1",
    "http://localhost:11434/v1",
    "http://192.168.1.10/v1",
    "http://10.0.0.5/v1",
    "http://172.16.3.4/v1",
    "http://169.254.169.254/latest/meta-data",
    "http://[::1]:8000/v1",
    "http://0.0.0.0/v1",
])
def test_rejects_private_and_link_local_addresses(url):
    """SSRF 防线：这些地址会让服务器去请求自己的内网。"""
    with pytest.raises(LLMOverrideError, match="内网|保留|禁止"):
        parse_override("sk-abc", url, None)


@pytest.mark.parametrize("host", [
    "metadata.google.internal",
    "instance-data",
    "api.internal",
    "foo.local",
])
def test_rejects_blocked_hostnames(host):
    with pytest.raises(LLMOverrideError, match="禁止"):
        parse_override("sk-abc", f"https://{host}/v1", None)


def test_rejects_whitespace_in_key():
    with pytest.raises(LLMOverrideError, match="空白"):
        parse_override("sk-abc def", "https://api.openai.com/v1", None)


def test_rejects_illegal_model_name():
    with pytest.raises(LLMOverrideError, match="模型名称"):
        parse_override("sk-abc", "https://api.openai.com/v1", "gpt-4o; rm -rf /")


def test_allowlist_enforced_when_configured(monkeypatch):
    monkeypatch.setenv("LLM_ALLOWED_HOSTS", "api.openai.com, api.moonshot.cn")
    # 白名单内：放行（含子域）
    assert parse_override("sk-abc", "https://api.openai.com/v1", None) is not None
    assert parse_override("sk-abc", "https://sub.api.openai.com/v1", None) is not None
    # 白名单外：拒绝
    with pytest.raises(LLMOverrideError, match="不在允许的厂商域名"):
        parse_override("sk-abc", "https://evil.example.com/v1", None)


def test_allowlist_empty_means_unrestricted(monkeypatch):
    monkeypatch.setenv("LLM_ALLOWED_HOSTS", "")
    assert parse_override("sk-abc", "https://any-vendor.example.com/v1", None) is not None


# ══════════════════════════════════════════════════════════════
# 2. 请求级上下文
# ══════════════════════════════════════════════════════════════


def test_context_defaults_to_none():
    assert get_current_override() is None


def test_use_override_sets_and_restores():
    ov = LLMOverride("k", "https://api.openai.com/v1", "gpt-4o-mini")
    with use_override(ov):
        assert get_current_override() is ov
    assert get_current_override() is None


def test_use_override_nested_restores_outer():
    outer = LLMOverride("k1", "https://api.openai.com/v1", "a")
    inner = LLMOverride("k2", "https://api.moonshot.cn/v1", "b")
    with use_override(outer):
        with use_override(inner):
            assert get_current_override() is inner
        assert get_current_override() is outer


def test_use_override_restores_after_exception():
    ov = LLMOverride("k", "https://api.openai.com/v1", "a")
    with pytest.raises(RuntimeError):
        with use_override(ov):
            raise RuntimeError("boom")
    assert get_current_override() is None


# ══════════════════════════════════════════════════════════════
# 3. LLM 客户端接线
# ══════════════════════════════════════════════════════════════


def test_resolve_provider_falls_back_to_config():
    key, base_url, model = llm_client._resolve_provider(None, None)
    # 服务端配置（测试环境可能为空），至少不抛异常且结构正确
    assert isinstance(key, str) and isinstance(base_url, str) and isinstance(model, str)


def test_resolve_provider_prefers_override():
    ov = LLMOverride("user-key", "https://api.moonshot.cn/v1", "moonshot-v1-8k")
    key, base_url, model = llm_client._resolve_provider(None, ov)
    assert (key, base_url, model) == ("user-key", "https://api.moonshot.cn/v1", "moonshot-v1-8k")


def test_resolve_provider_uses_context_override():
    ov = LLMOverride("ctx-key", "https://api.deepseek.com/v1", "deepseek-chat")
    with use_override(ov):
        key, base_url, model = llm_client._resolve_provider("extraction")
    assert (key, base_url, model) == ("ctx-key", "https://api.deepseek.com/v1", "deepseek-chat")


def test_resolve_provider_explicit_override_beats_context():
    ctx = LLMOverride("ctx-key", "https://api.deepseek.com/v1", "deepseek-chat")
    explicit = LLMOverride("explicit-key", "https://api.openai.com/v1", "gpt-4o-mini")
    with use_override(ctx):
        key, _, _ = llm_client._resolve_provider(None, explicit)
    assert key == "explicit-key"


def test_override_without_model_falls_back_to_configured_model(monkeypatch):
    monkeypatch.setattr(llm_client, "LLM_MODEL", "qwen-plus")
    ov = LLMOverride("k", "https://api.openai.com/v1", "")
    _, _, model = llm_client._resolve_provider(None, ov)
    assert model == "qwen-plus"


def test_get_client_uses_override(monkeypatch):
    captured = {}

    def fake_openai(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(llm_client, "OpenAI", fake_openai)
    ov = LLMOverride("user-key", "https://api.moonshot.cn/v1", "moonshot-v1-8k")
    llm_client.get_client(override=ov)

    assert captured["api_key"] == "user-key"
    assert captured["base_url"] == "https://api.moonshot.cn/v1"


def test_get_client_uses_context_override(monkeypatch):
    captured = {}
    monkeypatch.setattr(llm_client, "OpenAI", lambda **kw: captured.update(kw) or object())

    ov = LLMOverride("ctx-key", "https://api.openai.com/v1", "gpt-4o-mini")
    with use_override(ov):
        llm_client.get_client()

    assert captured["api_key"] == "ctx-key"


def test_cache_key_separates_vendors():
    """同一模型名接不同厂商时不能共用缓存。"""
    from src.services.llm_cache import build_cache_key

    kwargs = dict(model="gpt-4o-mini", temperature=0.2, messages=[{"role": "user", "content": "hi"}])
    a = build_cache_key(base_url="https://api.openai.com/v1", **kwargs)
    b = build_cache_key(base_url="https://gateway.example.com/v1", **kwargs)
    assert a != b
    # 不传 base_url 时保持向后兼容
    assert build_cache_key(**kwargs) == build_cache_key(**kwargs)


# ══════════════════════════════════════════════════════════════
# 4. HTTP 中间件
# ══════════════════════════════════════════════════════════════

_VALID_HEADERS = {
    "X-LLM-Key": "sk-user-key",
    "X-LLM-Base-URL": "https://api.openai.com/v1",
    "X-LLM-Model": "gpt-4o-mini",
}


def test_middleware_accepts_valid_override(client):
    resp = client.get("/api/health", headers=_VALID_HEADERS)
    assert resp.status_code == 200


def test_middleware_allows_requests_without_headers(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200


def test_middleware_rejects_private_base_url(client):
    resp = client.get("/api/health", headers={
        "X-LLM-Key": "sk-user-key",
        "X-LLM-Base-URL": "http://169.254.169.254/latest/meta-data",
    })
    assert resp.status_code == 400
    assert "内网" in resp.text or "保留" in resp.text


def test_middleware_rejects_incomplete_config(client):
    resp = client.get("/api/health", headers={"X-LLM-Base-URL": "https://api.openai.com/v1"})
    assert resp.status_code == 400
    assert "API Key" in resp.text


def test_middleware_does_not_leak_between_requests(client):
    """一次带 BYOK 的请求结束后，上下文必须还原。"""
    assert client.get("/api/health", headers=_VALID_HEADERS).status_code == 200
    assert get_current_override() is None
    assert client.get("/api/health").status_code == 200
    assert get_current_override() is None
