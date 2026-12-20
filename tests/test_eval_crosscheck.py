# -*- coding: utf-8 -*-
"""跨模型一致性校验模块测试 —— 多 LLM 独立抽取同一篇论文并比对"""
import json
from unittest.mock import patch

from eval.crosscheck import compare_values, cross_check_extraction
from src.agents.extraction_agent import run_extraction
from eval.grounding import NOT_MENTIONED


def make_result_a():
    return {
        "基础信息": {
            "title": "Attention Is All You Need",
            "authors": "Vaswani et al.",
            "year": "2017",
            "task_direction": "序列建模",
        },
        "核心技术": {
            "model_architecture": "Transformer",
            "algorithm_idea": "完全基于注意力机制",
            "improvement": NOT_MENTIONED,
        },
        "实验配置": {
            "datasets": ["WMT14"],
            "experiment_env": NOT_MENTIONED,
            "metrics": "BLEU",
        },
        "对比基准": {
            "baselines": NOT_MENTIONED,
            "comparison_models": NOT_MENTIONED,
            "ablation_conclusion": NOT_MENTIONED,
        },
        "论文短板": {
            "limitations": NOT_MENTIONED,
            "unsolved_problems": NOT_MENTIONED,
            "optimization_direction": NOT_MENTIONED,
        },
    }


def make_result_b():
    result = make_result_a()
    # 与 A 的差异：algorithm_idea 不同 → mismatch；datasets 更完整 → partial
    result["核心技术"]["algorithm_idea"] = "依赖自注意力层"
    result["实验配置"]["datasets"] = ["WMT14", "WMT15"]
    return result


def test_compare_values_exact_match():
    assert compare_values("BLEU", "bleu") == "match"


def test_compare_values_list_any_order_match():
    assert compare_values(["A", "B"], ["B", "A"]) == "match"


def test_compare_values_subset_is_partial():
    assert compare_values(["A", "B"], ["A"]) == "partial"


def test_compare_values_disjoint_is_mismatch():
    assert compare_values("A", "B") == "mismatch"


def test_compare_values_both_not_mentioned_match():
    assert compare_values(NOT_MENTIONED, NOT_MENTIONED) == "match"


def test_compare_values_one_not_mentioned_mismatch():
    assert compare_values("A", NOT_MENTIONED) == "mismatch"


def test_compare_values_translated_prose_high_term_overlap_is_partial():
    a = "KTO基于货币赌博的Kahneman-Tversky价值函数与人类感知不同"
    b = "KTO基于金钱赌博的前景理论价值函数，可能与人类对文本的感知不同"
    assert compare_values(a, b) in ("match", "partial")


def test_compare_values_genuinely_different_content_is_mismatch():
    a = "Llama-3 8B, Qwen2.5 3B Instruct, Pythia models"
    b = "Mistral 7B模型、GPT-4作为裁判、第三方数据标注服务"
    assert compare_values(a, b) == "mismatch"


def test_cross_check_uses_two_providers_and_computes_agreement():
    with patch("eval.crosscheck.run_extraction") as mock_run:
        mock_run.side_effect = [
            {"extraction_result": make_result_a(), "extraction_error": False},
            {"extraction_result": make_result_b(), "extraction_error": False},
        ]
        result = cross_check_extraction("short paper text")

    assert mock_run.call_count == 2
    providers = [call.kwargs.get("provider") for call in mock_run.call_args_list]
    assert providers == ["extraction", "default"]

    assert result["total_fields"] == 16
    # 已提取 6 个字段，其余 9 个都是"未提及/未提及"→ match
    # mismatch: algorithm_idea；partial: datasets；其余 match
    assert result["mismatch"] >= 1
    assert result["partial"] >= 1
    assert result["match"] + result["partial"] + result["mismatch"] == 16
    assert 0.0 <= result["agreement_rate"] <= 1.0
    disagreements = result["disagreements"]
    assert any(r["field"] == "algorithm_idea" for r in disagreements)


@patch("src.agents.extraction_agent.chat_completion")
def test_run_extraction_provider_passthrough_default(mock_llm):
    mock_llm.return_value = json.dumps({}, ensure_ascii=False)
    run_extraction("short paper text")
    _, kwargs = mock_llm.call_args
    assert kwargs["provider"] == "extraction"


@patch("src.agents.extraction_agent.chat_completion")
def test_run_extraction_provider_passthrough_override(mock_llm):
    mock_llm.return_value = json.dumps({}, ensure_ascii=False)
    run_extraction("short paper text", provider="default")
    _, kwargs = mock_llm.call_args
    assert kwargs["provider"] == "default"
