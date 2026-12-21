# -*- coding: utf-8 -*-
"""向量模型未配置时的守卫测试。

背景：用户未配置向量模型时，collection.add 会落到 Chroma 服务端
默认向量化上，其内置 tokenizers 在部分环境直接崩溃
（'tokenizers.Tokenizer' object has no attribute 'enable_truncation'），
上传结果里甩出内部堆栈。守卫语义：
- add_paper_to_vector：返回 -1（跳过，不抛异常）
- search_papers：返回 []（调用方优雅降级）
- BYOK 有对话模型但没填向量模型：视为没有向量能力
"""
import os

import pytest

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from tests._dependency_stubs import install_stubs  # noqa: E402

install_stubs()

from src.services import vector_store as vs  # noqa: E402
from src.services.llm_override import LLMOverride, use_override  # noqa: E402


@pytest.fixture
def no_embedding(monkeypatch):
    """强制 get_embedding_function 返回 None，并确保不会碰到 Chroma。"""
    monkeypatch.setattr(vs, "get_embedding_function", lambda: None)
    calls = {"client": 0}

    def _no_client():
        calls["client"] += 1
        raise AssertionError("未配置向量模型时不应触碰 Chroma")

    monkeypatch.setattr(vs, "get_chroma_client", _no_client)
    return calls


def test_add_returns_minus_one_without_embedding(no_embedding):
    assert vs.add_paper_to_vector("p1", "text " * 100, user_id="u1") == -1
    assert no_embedding["client"] == 0


def test_search_returns_empty_without_embedding(no_embedding):
    assert vs.search_papers("query", user_id="u1") == []
    assert no_embedding["client"] == 0


def test_override_without_embedding_model_means_no_vector(monkeypatch):
    """填了对话 key 但向量模型留空：不应构造指向任意厂商的 embedding 函数。"""
    captured = {}

    class _FakeEmb:
        def __init__(self, api_key, base_url, model):
            captured.update(api_key=api_key, model=model)

    monkeypatch.setattr(vs, "OpenAICompatibleEmbeddingFunction", _FakeEmb)
    monkeypatch.setattr(vs, "EMBEDDING_API_KEY", "")

    ov = LLMOverride(api_key="sk-user", base_url="https://api.deepseek.com/v1",
                     model="deepseek-chat", embedding_model="")
    with use_override(ov):
        assert vs.get_embedding_function() is None

    assert captured == {}, "没有向量模型时不应创建 embedding 函数"


def test_override_with_embedding_model_still_works(monkeypatch):
    from src.services import vector_store

    captured = {}

    class _FakeEmb:
        def __init__(self, api_key, base_url, model):
            captured.update(api_key=api_key, base_url=base_url, model=model)

    monkeypatch.setattr(vector_store, "OpenAICompatibleEmbeddingFunction", _FakeEmb)
    ov = LLMOverride(api_key="sk-user", base_url="https://api.openai.com/v1",
                     model="gpt-4o-mini", embedding_model="text-embedding-3-small")
    with use_override(ov):
        vector_store.get_embedding_function()
    assert captured == {"api_key": "sk-user",
                        "base_url": "https://api.openai.com/v1",
                        "model": "text-embedding-3-small"}
