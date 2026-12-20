# -*- coding: utf-8 -*-
"""RAG 对话服务测试"""
import os
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.agents.chat_service import build_chat_messages, build_chat_context


class TestBuildChatContext:
    """构建 RAG 上下文测试"""

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_includes_paper_title(self, mock_search, mock_paper, mock_ext):
        mock_ext.return_value = None
        mock_paper.return_value = {"title": "Test Paper", "user_id": "u1"}
        mock_search.return_value = [
            {"document": "Some chunk text about transformers."},
        ]

        context = build_chat_context(["p1"], "What is this paper about?")
        assert "Test Paper" in context
        assert "transformers" in context

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_includes_vector_chunks(self, mock_search, mock_paper, mock_ext):
        mock_ext.return_value = None
        mock_paper.return_value = {"title": "Paper", "user_id": "u1"}
        mock_search.return_value = [
            {"document": "The transformer architecture uses self-attention."},
            {"document": "Multi-head attention improves performance."},
        ]

        context = build_chat_context(["p1"], "attention mechanism")
        assert "self-attention" in context
        assert "Multi-head" in context

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_no_results(self, mock_search, mock_paper, mock_ext):
        mock_ext.return_value = None
        mock_paper.return_value = {"title": "Paper", "user_id": "u1"}
        mock_search.return_value = []

        context = build_chat_context(["p1"], "query")
        assert "未检索到" in context

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_multiple_papers(self, mock_search, mock_paper, mock_ext):
        mock_ext.return_value = None
        mock_paper.side_effect = [
            {"title": "Paper A", "user_id": "u1"},
            {"title": "Paper B", "user_id": "u1"},
        ]
        mock_search.return_value = [{"document": "chunk text"}]

        context = build_chat_context(["p1", "p2"], "compare papers")
        assert "Paper A" in context
        assert "Paper B" in context

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_includes_extraction_summary(self, mock_search, mock_paper, mock_ext):
        mock_ext.return_value = {
            "核心技术": {"model_architecture": "Transformer", "improvement": "Multi-head"},
            "论文短板": {"limitations": "计算开销大", "unsolved_problems": "未提及"},
        }
        mock_paper.return_value = {"title": "Paper", "user_id": "u1"}
        mock_search.return_value = [{"document": "raw chunk content"}]

        context = build_chat_context(["p1"], "architecture")
        assert "Transformer" in context
        assert "Multi-head" in context
        assert "raw chunk content" in context

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_no_search_but_has_extraction(self, mock_search, mock_paper, mock_ext):
        mock_ext.return_value = {
            "基础信息": {"title": "Paper X"},
            "核心技术": {"model_architecture": "ViT"},
        }
        mock_paper.return_value = {"title": "Paper X", "user_id": "u1"}
        mock_search.return_value = []

        context = build_chat_context(["p1"], "architecture")
        assert "ViT" in context
        assert "未检索到" not in context

    @patch("src.agents.chat_service.get_extraction")
    @patch("src.agents.chat_service.get_paper_by_id")
    @patch("src.agents.chat_service.search_papers")
    def test_context_extraction_failure_ignored(self, mock_search, mock_paper, mock_ext):
        mock_ext.side_effect = RuntimeError("db down")
        mock_paper.return_value = {"title": "Paper", "user_id": "u1"}
        mock_search.return_value = [{"document": "survives chunk"}]

        context = build_chat_context(["p1"], "query")
        assert "survives chunk" in context


class TestBuildChatMessages:
    """构建对话消息列表测试"""

    @patch("src.agents.chat_service.build_chat_context")
    def test_messages_start_with_system(self, mock_ctx):
        mock_ctx.return_value = "some context"

        messages = build_chat_messages(["p1"], "Hello", [])
        assert messages[0]["role"] == "system"

    @patch("src.agents.chat_service.build_chat_context")
    def test_messages_include_user_message(self, mock_ctx):
        mock_ctx.return_value = ""

        messages = build_chat_messages([], "Hello", [])
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"] == "Hello"

    @patch("src.agents.chat_service.build_chat_context")
    def test_messages_include_history(self, mock_ctx):
        mock_ctx.return_value = ""

        history = [
            {"role": "user", "content": "Previous question"},
            {"role": "assistant", "content": "Previous answer"},
        ]

        messages = build_chat_messages([], "New question", history)
        roles = [m["role"] for m in messages]
        assert "user" in roles
        assert "assistant" in roles

    @patch("src.agents.chat_service.build_chat_context")
    def test_messages_no_papers(self, mock_ctx):
        messages = build_chat_messages([], "Hello", [])
        mock_ctx.assert_not_called()
        assert any(m["role"] == "system" for m in messages)

    @patch("src.agents.chat_service.build_chat_context")
    def test_message_order(self, mock_ctx):
        mock_ctx.return_value = "context"

        history = [
            {"role": "user", "content": "Q1"},
            {"role": "assistant", "content": "A1"},
        ]

        messages = build_chat_messages(["p1"], "Q2", history)
        assert messages[0]["role"] == "system"
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"] == "Q2"

    @patch("src.agents.chat_service.build_chat_context")
    def test_system_prompt_anti_hallucination(self, mock_ctx):
        mock_ctx.return_value = "context"
        messages = build_chat_messages(["p1"], "Hello", [])
        system_content = messages[0]["content"]
        assert "不要编造" in system_content or "未明确提及" in system_content


class TestRenderExtraction:
    """抽取摘要渲染测试"""

    def test_skips_placeholder_values(self):
        from src.agents.chat_service import _render_extraction
        data = {"基本信息": {"title": "Paper A", "year": "未提及", "authors": "Not mentioned"}}
        text = _render_extraction(data)
        assert "Paper A" in text
        assert "未提及" not in text
        assert "Not mentioned" not in text
