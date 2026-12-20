# -*- coding: utf-8 -*-
"""上下文瘦身（省 token）测试"""
import pytest
from unittest.mock import patch

from src.agents import chat_service
from src.agents.chat_service import build_chat_context, build_chat_messages


@pytest.fixture
def slim_limits(monkeypatch):
    monkeypatch.setattr(chat_service, "CHAT_MAX_HISTORY_MESSAGES", 6)
    monkeypatch.setattr(chat_service, "CHAT_MAX_CHUNKS_PER_PAPER", 3)
    monkeypatch.setattr(chat_service, "CHAT_CONTEXT_MAX_CHARS", 200)
    yield


# === 聊天历史截断 ===

def test_chat_history_truncated_to_recent(slim_limits):
    history = []
    for i in range(20):
        history.append({"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"})

    messages = build_chat_messages([], "current", history)

    assert messages[0]["role"] == "system"
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"] == "current"
    hist_msgs = messages[1:-1]
    assert len(hist_msgs) == 6
    assert hist_msgs[-1]["content"] == "m19"  # 保留最近 6 条中的最后一条


def test_chat_history_untouched_when_small(slim_limits):
    history = [
        {"role": "user", "content": "q0"},
        {"role": "assistant", "content": "a0"},
    ]
    messages = build_chat_messages([], "current", history)
    hist_msgs = messages[1:-1]
    assert len(hist_msgs) == 2


def test_chat_history_no_history(slim_limits):
    messages = build_chat_messages([], "current", [])
    assert messages[-1]["content"] == "current"


# === 聊天上下文 chunk 上限 ===

@patch("src.agents.chat_service.get_paper_by_id")
@patch("src.agents.chat_service.search_papers")
def test_chat_context_chunk_limit_applied(mock_search, mock_paper, slim_limits):
    mock_paper.return_value = {"title": "Paper A"}
    mock_search.return_value = [
        {"document": f"chunk{i}"} for i in range(5)
    ]

    context = build_chat_context(["p1"], "query")

    _, kwargs = mock_search.call_args
    assert kwargs["top_k"] == 3  # 默认来自 CHAT_MAX_CHUNKS_PER_PAPER


# === 聊天上下文长度上限 ===

@patch("src.agents.chat_service.get_paper_by_id")
@patch("src.agents.chat_service.search_papers")
def test_chat_context_truncated_when_long(mock_search, mock_paper, slim_limits):
    mock_paper.return_value = {"title": "Paper A"}
    # 每个 chunk 都超长，拼接后必然超 CHAT_CONTEXT_MAX_CHARS=200
    mock_search.return_value = [{"document": "x" * 300}]

    context = build_chat_context(["p1"], "query")

    assert "[context truncated]" in context
    assert len(context) <= 200 + len("\n\n[context truncated]")


# === 对比 chunk 上限 ===

def test_retrieve_chunks_caps_per_paper():
    from src.agents import comparison_agent as ca

    with patch.object(ca, "COMPARISON_MAX_CHUNKS_PER_PAPER", 3), \
         patch.object(ca, "get_paper_by_id", return_value={"title": "Paper A"}), \
         patch.object(ca, "resolve_paper_context",
                      return_value=("block", False)) as mock_resolve, \
         patch.object(ca, "search_papers", return_value=[
             {"document": f"chunk{i}", "metadata": {}, "distance": 0.1}
             for i in range(4)
         ]):
        out = ca.retrieve_chunks({"paper_ids": ["p1"], "user_id": "u1", "paper_titles": {}})

    chunks = out["retrieved_chunks"]["p1"]
    assert len(chunks) == 3
    assert out["context_blocks"]["p1"]["text"] == "block"
    assert mock_resolve.call_count == 1