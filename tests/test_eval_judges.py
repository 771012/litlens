# -*- coding: utf-8 -*-
"""评测模块测试 - LLM-as-Judge"""
import os
import json
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from eval.judges import (
    _extract_json_block,
    _parse_judge_response,
    _enrich_result,
    judge_extraction,
    judge_comparison,
    judge_chat,
    judge_consistency,
    judge_hallucination,
    DEFAULT_ERROR_RESULT,
)


class TestExtractJsonBlock:
    """JSON 提取测试"""

    def test_extract_from_code_block(self):
        text = 'Some text\n`json\n{"score": 4.5}\n`\nMore text'
        result = _extract_json_block(text)
        assert result == '{"score": 4.5}'

    def test_extract_from_generic_block(self):
        text = '`\n{"score": 3.0}\n`'
        result = _extract_json_block(text)
        assert result == '{"score": 3.0}'

    def test_extract_raw_json(self):
        text = 'The result is {"score": 4.0} as shown'
        result = _extract_json_block(text)
        assert '"score"' in result

    def test_extract_no_json(self):
        text = 'No JSON here at all'
        result = _extract_json_block(text)
        assert result is None

    def test_extract_nested_json(self):
        text = '{"overall": 4.0, "details": {"strengths": "good", "weaknesses": "none"}}'
        result = _extract_json_block(text)
        assert "details" in result


class TestParseJudgeResponse:
    """Judge 响应解析测试"""

    def test_parse_valid_json(self):
        response = json.dumps({"overall": 4.5, "strengths": "Good paper"})
        result = _parse_judge_response(response)
        assert result["overall"] == 4.5

    def test_parse_with_code_block(self):
        response = '`json\n{"overall": 3.0}\n`'
        result = _parse_judge_response(response)
        assert result["overall"] == 3.0

    def test_parse_empty_response(self):
        result = _parse_judge_response("")
        assert result["error"] == "empty_response"

    def test_parse_no_json(self):
        result = _parse_judge_response("No JSON here")
        assert result["error"] == "no_json_found"

    def test_parse_trailing_comma_fix(self):
        response = '{"overall": 4.0, "strengths": "good",}'
        result = _parse_judge_response(response)
        assert result["overall"] == 4.0

    def test_parse_invalid_json(self):
        response = '{"overall": invalid,}'
        result = _parse_judge_response(response)
        assert "error" in result


class TestEnrichResult:
    """结果增强测试"""

    def test_add_eval_type(self):
        result = {"overall": 4.0}
        enriched = _enrich_result(result, "extraction")
        assert enriched["eval_type"] == "extraction"

    def test_add_trustworthiness(self):
        result = {"overall": 4.5}
        enriched = _enrich_result(result, "extraction")
        assert "trustworthiness" in enriched
        assert "level" in enriched["trustworthiness"]

    def test_trustworthiness_from_consistency(self):
        result = {"consistency": 3.5}
        enriched = _enrich_result(result, "consistency")
        assert "trustworthiness" in enriched

    def test_trustworthiness_from_hallucination(self):
        result = {"hallucination_score": 2.0}
        enriched = _enrich_result(result, "hallucination")
        assert "trustworthiness" in enriched

    def test_no_trustworthiness_without_score(self):
        result = {"error": "no_score"}
        enriched = _enrich_result(result, "extraction")
        assert "trustworthiness" not in enriched


class TestJudgeExtraction:
    """抽取评测测试"""

    @patch("eval.judges.chat_completion")
    def test_judge_extraction_returns_score(self, mock_llm):
        mock_llm.return_value = json.dumps({
            "overall": 4.0,
            "strengths": "Good extraction",
            "weaknesses": "Missing some details",
        })

        result = judge_extraction("Test Paper", {"基础信息": {"title": "Test"}})
        assert "overall" in result
        assert result["eval_type"] == "extraction"

    @patch("eval.judges.chat_completion")
    def test_judge_extraction_llm_failure(self, mock_llm):
        mock_llm.side_effect = Exception("LLM error")

        result = judge_extraction("Test Paper", {"基础信息": {"title": "Test"}})
        assert result["overall"] == 0
        assert "error" in result


class TestJudgeComparison:
    """对比评测测试"""

    @patch("eval.judges.chat_completion")
    def test_judge_comparison_returns_score(self, mock_llm):
        mock_llm.return_value = json.dumps({
            "overall": 3.5,
            "strengths": "Comprehensive comparison",
            "weaknesses": "Could be more detailed",
        })

        result = judge_comparison(3, "# 对比报告\nTest report")
        assert "overall" in result
        assert result["eval_type"] == "comparison"

    @patch("eval.judges.chat_completion")
    def test_judge_comparison_failure(self, mock_llm):
        mock_llm.side_effect = Exception("LLM error")

        result = judge_comparison(2, "Report")
        assert result["overall"] == 0


class TestJudgeChat:
    """对话评测测试"""

    @patch("eval.judges.chat_completion")
    def test_judge_chat_returns_score(self, mock_llm):
        mock_llm.return_value = json.dumps({
            "overall": 4.0,
            "relevance": 4.5,
            "accuracy": 3.5,
        })

        result = judge_chat("What is attention?", "Attention is a mechanism...")
        assert "overall" in result
        assert result["eval_type"] == "chat"


class TestJudgeConsistency:
    """一致性评测测试"""

    @patch("eval.judges.chat_completion")
    def test_judge_consistency_returns_score(self, mock_llm):
        mock_llm.return_value = json.dumps({
            "consistency": 4.0,
            "analysis": "Results are consistent",
        })

        extraction_1 = {"基础信息": {"title": "Run 1"}}
        extraction_2 = {"基础信息": {"title": "Run 2"}}
        result = judge_consistency(extraction_1, extraction_2)
        assert "consistency" in result
        assert result["eval_type"] == "consistency"


class TestJudgeHallucination:
    """幻觉检测测试"""

    @patch("eval.judges.chat_completion")
    def test_judge_hallucination_returns_score(self, mock_llm):
        mock_llm.return_value = json.dumps({
            "hallucination_score": 2.0,
            "hallucinated_claims": ["claim 1"],
            "grounded_claims": ["claim 2"],
        })

        extraction = {"基础信息": {"title": "Test"}}
        ai_content = "The model achieves 95% accuracy"
        result = judge_hallucination("Test Paper", extraction, ai_content)
        assert "hallucination_score" in result
        assert result["eval_type"] == "hallucination"
