# -*- coding: utf-8 -*-
"""RAG 对比服务测试"""
import os
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services.comparison import compare_papers


class TestComparePapers:
    """RAG 驱动的多篇对比测试（mock Agent）"""

    @patch("src.agents.comparison_agent.run_comparison")
    @patch("src.services.comparison.get_paper_by_id")
    def test_compare_with_agent(self, mock_get_paper, mock_run):
        mock_get_paper.return_value = {"title": "Test Paper", "user_id": "u1"}
        mock_run.return_value = {"final_report": "# 对比报告\n测试内容"}

        result = compare_papers(["p1", "p2"], {"p1": "Paper 1", "p2": "Paper 2"})
        assert "对比报告" in result["report"]

    @patch("src.agents.comparison_agent.run_comparison")
    @patch("src.services.comparison.get_paper_by_id")
    def test_compare_agent_failure(self, mock_get_paper, mock_run):
        mock_get_paper.return_value = {"title": "Test Paper", "user_id": "u1"}
        mock_run.side_effect = Exception("LLM failed")

        result = compare_papers(["p1", "p2"])
        assert "失败" in result["report"]

    @patch("src.agents.comparison_agent.run_comparison")
    @patch("src.services.comparison.get_paper_by_id")
    def test_compare_auto_fetches_titles(self, mock_get_paper, mock_run):
        mock_get_paper.return_value = {"title": "Auto Title", "user_id": "u1"}
        mock_run.return_value = {"final_report": "报告"}

        result = compare_papers(["p1", "p2"])
        assert result["report"] == "报告"
        mock_run.assert_called_once()
        call_kwargs = mock_run.call_args
        assert "paper_titles" in call_kwargs.kwargs or len(call_kwargs.args) >= 2
