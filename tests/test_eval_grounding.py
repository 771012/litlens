# -*- coding: utf-8 -*-
"""可溯源校验模块测试 —— 不依赖人工标注的抽取准确性验证"""
import json
import pytest
from unittest.mock import patch

from eval.grounding import (
    normalize_text,
    flatten_extraction,
    value_supported_deterministic,
    verify_extraction_grounding,
    _heuristic_verdict,
    _build_source_context,
    _find_span,
    _detect_sections,
    _section_at,
    _section_text,
    VERIFIER_PROMPT,
    NOT_MENTIONED,
)

PAPER_TEXT = (
    "Attention Is All You Need. Ashish Vaswani, Noam Shazeer. 2017.\n"
    "Abstract. We propose the Transformer architecture for sequence modeling, "
    "relying entirely on attention mechanisms. We evaluate on the WMT14 "
    "English-to-German translation task and use BLEU as the evaluation metric."
)

SECTIONED_PAPER = (
    "KTO: Model Alignment as Prospect Theoretic Optimization\n"
    "Kawin Ethayarajh, Winnie Xu\n2024\n"
    "Abstract\nWe propose the Transformer architecture for sequence modeling.\n"
    "1 Introduction\nWe study model alignment for generative models.\n"
    "3 Method\nWe introduce HALOs and KTO algorithm.\n"
    "4 Experiments\nWe evaluate on WMT14 dataset and use BLEU metric with Mistral 7B.\n"
    "5 Conclusion\nOur method works well.\n"
    "Limitations\nOur method assumes unbiased preferences.\n"
    "Future Work\nWe plan to scale to images.\n"
)


def make_sectioned_extraction():
    return {
        "基础信息": {
            "title": "KTO: Model Alignment as Prospect Theoretic Optimization",
            "authors": "Kawin Ethayarajh, Winnie Xu",
            "year": "2024",
            "task_direction": "We study model alignment for generative models",
        },
        "核心技术": {
            "model_architecture": "We introduce HALOs and KTO algorithm",
            "algorithm_idea": NOT_MENTIONED,
            "improvement": NOT_MENTIONED,
        },
        "实验配置": {
            "datasets": ["WMT14"],
            "experiment_env": "Mistral 7B",
            "metrics": "BLEU",
        },
        "对比基准": {
            "baselines": NOT_MENTIONED,
            "comparison_models": NOT_MENTIONED,
            "ablation_conclusion": NOT_MENTIONED,
        },
        "论文短板": {
            "limitations": "WMT14",
            "unsolved_problems": NOT_MENTIONED,
            "optimization_direction": NOT_MENTIONED,
        },
    }


def make_extraction():
    return {
        "基础信息": {
            "title": "Attention Is All You Need",
            "authors": "Ashish Vaswani",
            "year": "2017",
            "task_direction": NOT_MENTIONED,
        },
        "核心技术": {
            "model_architecture": "Transformer",
            "algorithm_idea": NOT_MENTIONED,
            "improvement": NOT_MENTIONED,
        },
        "实验配置": {
            "datasets": ["WMT14"],
            "experiment_env": "一个编造的环境名 XyznovaGPU",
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


def test_normalize_text_lowercase_and_collapse():
    assert normalize_text("  BLEU   score ") == "bleu score"
    assert normalize_text("Attention“Is”All") == 'attention"is"all'


def test_flatten_extraction_returns_all_fields():
    rows = flatten_extraction(make_extraction())
    assert len(rows) == 16
    assert ("基础信息", "title", "Attention Is All You Need") in rows
    assert ("论文短板", "optimization_direction", NOT_MENTIONED) in rows


def test_deterministic_exact_match():
    result = value_supported_deterministic("BLEU", PAPER_TEXT)
    assert result["supported"] is True
    assert result["method"] == "exact"


def test_deterministic_exact_match_rejects_cross_line_assembly():
    # 标题后紧跟 Abstract 标题行的跨行拼接不应被精确匹配误判为有依据
    text = "KTO: Model Alignment as Prospect Theoretic Optimization\nAbstract\nWe propose a method."
    value = "KTO: Model Alignment as Prospect Theoretic Optimization Abstract"
    result = value_supported_deterministic(value, text)
    assert result["supported"] is False


def test_deterministic_exact_match_accepts_same_line_phrase():
    text = "This paper studies KTO: Model Alignment as Prospect Theoretic Optimization Abstract concepts."
    value = "KTO: Model Alignment as Prospect Theoretic Optimization Abstract"
    result = value_supported_deterministic(value, text)
    assert result["supported"] is True


def test_deterministic_list_all_found():
    result = value_supported_deterministic(["WMT14", "BLEU"], PAPER_TEXT)
    assert result["supported"] is True
    assert result["method"] == "list"


def test_deterministic_list_missing_item():
    result = value_supported_deterministic(["WMT14", "DoesNotExistDataset"], PAPER_TEXT)
    assert result["supported"] is False
    assert result["method"] == "missing_terms"
    assert "DoesNotExistDataset" in result["missing_terms"]


def test_deterministic_enumeration_all_terms_present_supported():
    # 枚举型值（数据集/指标列表）英文术语全部在原文中出现 → 术语级放行
    result = value_supported_deterministic(
        "BLEU（双语评估）, WMT14（数据集）, Transformer（模型）", PAPER_TEXT
    )
    assert result["supported"] is True
    assert result["method"] == "terms"


def test_deterministic_prose_with_all_terms_present_not_auto_supported():
    # 散文型值即使英文术语都在，也不能自动放行（防止跨行拼接掩盖问题）→ 交 LLM
    result = value_supported_deterministic(
        "We propose a Transformer architecture for sequence modeling relying on attention mechanisms",
        PAPER_TEXT,
    )
    assert result["supported"] is False
    assert result["method"] is None


def test_deterministic_placeholder():
    result = value_supported_deterministic(NOT_MENTIONED, PAPER_TEXT)
    assert result["supported"] is True
    assert result["method"] == "placeholder"


def test_grounding_counts_placeholder_and_unsupported_without_llm():
    result = verify_extraction_grounding(make_extraction(), PAPER_TEXT, use_llm=False)
    # 已提取字段: title/authors/year/model_architecture/datasets/experiment_env/metrics = 7
    assert result["total_fields"] == 7
    assert result["not_mentioned"] == 9
    assert result["supported"] == 6  # experiment_env 无依据
    assert result["unsupported"] == 1
    assert result["support_rate"] == round(6 / 7, 4)
    unsupported = result["unsupported_fields"]
    assert len(unsupported) == 1
    assert unsupported[0]["field"] == "experiment_env"
    assert unsupported[0]["method"] == "missing_terms"
    assert "XyznovaGPU" in unsupported[0]["reason"]


@patch("eval.grounding.chat_completion")
def test_grounding_llm_fallback_recovers_translated_value(mock_llm):
    # 抽取值为中文翻译，确定性判定失败 → LLM 复核判定 supported
    mock_llm.return_value = json.dumps(
        {"supported": True, "span": "We propose the Transformer architecture", "reason": "值是对原文的中文翻译"},
        ensure_ascii=False,
    )
    extraction = make_extraction()
    extraction["核心技术"]["algorithm_idea"] = "提出了一种完全基于注意力机制的序列建模方法"

    result = verify_extraction_grounding(extraction, PAPER_TEXT, use_llm=True)
    record = next(
        r for r in result["fields"]
        if r["category"] == "核心技术" and r["field"] == "algorithm_idea"
    )
    assert record["supported"] is True
    assert record["method"] == "llm"
    assert mock_llm.call_count >= 1


@patch("eval.grounding.chat_completion")
def test_grounding_llm_rejects_unsupported_value(mock_llm):
    mock_llm.return_value = json.dumps(
        {"supported": False, "span": "", "reason": "原文没有该内容"},
        ensure_ascii=False,
    )
    extraction = make_extraction()
    extraction["核心技术"]["algorithm_idea"] = "提出了一种完全基于注意力机制的序列建模方法"

    result = verify_extraction_grounding(extraction, PAPER_TEXT, use_llm=True)
    record = next(
        r for r in result["unsupported_fields"]
        if r["field"] == "algorithm_idea"
    )
    assert record["supported"] is False
    assert record["method"] == "llm"


@patch("eval.grounding.chat_completion")
def test_grounding_llm_accepts_result_key_alias(mock_llm):
    # 部分模型回复用 result 键而非 supported，解析必须兼容
    mock_llm.return_value = json.dumps(
        {"result": True, "span": "We propose the Transformer architecture", "reason": "原文明确支持"},
        ensure_ascii=False,
    )
    extraction = make_extraction()
    extraction["核心技术"]["algorithm_idea"] = "提出了一种完全基于注意力机制的序列建模方法"
    result = verify_extraction_grounding(extraction, PAPER_TEXT, use_llm=True)
    record = next(
        r for r in result["fields"]
        if r["category"] == "核心技术" and r["field"] == "algorithm_idea"
    )
    assert record["supported"] is True
    assert record["method"] == "llm"


def test_grounding_llm_disabled_keeps_deterministic_only():
    extraction = make_extraction()
    extraction["核心技术"]["algorithm_idea"] = "提出了一种完全基于注意力机制的序列建模方法"
    result = verify_extraction_grounding(extraction, PAPER_TEXT, use_llm=False)
    assert result["unsupported"] == 2  # algorithm_idea + experiment_env


def test_heuristic_verdict_extracts_from_markdown():
    assert _heuristic_verdict("### 核查报告\n**判定** ❌ 未找到依据") is False
    assert _heuristic_verdict("✅ 有依据，原文明确出现") is True
    assert _heuristic_verdict("无法判定") is None


def test_verifier_prompt_contains_json_keyword_for_json_mode():
    # qwen 的 json_object 模式要求消息中包含 "json" 字样，否则返回 400
    assert "json" in VERIFIER_PROMPT.lower()


def test_build_source_context_locates_terms_in_middle():
    # 值中的英文术语出现在论文中部，窗口应聚焦到该位置而非只取开头
    body = "A" * 3000 + "Winrate 和 LLM-as-a-judge 出现在论文中部" + "B" * 3000
    ctx = _build_source_context("Winrate（胜率）, automated LLM-as-a-judge evaluations", body, max_chars=1000)
    assert "Winrate" in ctx
    assert "LLM-as-a-judge" in ctx
    assert len(ctx) <= 1000


def test_build_source_context_even_sampling_covers_head_middle_tail():
    # 纯中文翻译值无法按术语定位 → 全文均匀抽样，头/中/尾都应覆盖
    text = "HEAD-PART " + "M" * 4000 + " MIDDLE-PART " + "M" * 4000 + " TAIL-PART-LIMITATIONS"
    ctx = _build_source_context("基于货币赌博的前景理论价值函数", text, max_chars=1000)
    assert "HEAD-PART" in ctx
    assert "MIDDLE-PART" in ctx
    assert "TAIL-PART-LIMITATIONS" in ctx


def test_detect_sections_and_section_at():
    boundaries = _detect_sections(SECTIONED_PAPER)
    assert boundaries[0] == (0, "header")
    names = [name for _, name in boundaries]
    assert "abstract" in names
    assert "method" in names
    assert "experiments" in names
    assert "limitations" in names
    idx = SECTIONED_PAPER.find("BLEU")
    assert _section_at(idx, boundaries) == "experiments"
    assert _section_at(0, boundaries) == "header"


def test_find_span_returns_original_position():
    span, start = _find_span("BLEU", SECTIONED_PAPER)
    assert span is not None
    assert start >= 0
    assert SECTIONED_PAPER[start:start + 4].lower() == "bleu"


def test_grounding_section_hit_and_off_section():
    result = verify_extraction_grounding(make_sectioned_extraction(), SECTIONED_PAPER, use_llm=False)
    assert result["supported"] == 9
    assert result["unsupported"] == 0
    assert len(result["off_section_fields"]) == 1
    off = result["off_section_fields"][0]
    assert off["field"] == "limitations"
    assert off["source_section"] == "experiments"
    assert off["section_match"] is False

    title_record = next(r for r in result["fields"] if r["field"] == "title")
    assert title_record["source_section"] == "header"
    assert title_record["section_match"] is True

    metrics_record = next(r for r in result["fields"] if r["field"] == "metrics")
    assert metrics_record["source_section"] == "experiments"
    assert metrics_record["section_match"] is True


def test_section_text_extracts_expected_sections():
    boundaries = _detect_sections(SECTIONED_PAPER)
    text = _section_text(
        SECTIONED_PAPER, boundaries,
        ("future work", "conclusion", "limitations"), max_chars=5000,
    )
    assert "We plan to scale to images" in text
    assert "Our method works well" in text
    assert "We propose the Transformer architecture" not in text  # 不包含方法/摘要章节


def test_section_text_empty_when_section_missing():
    boundaries = _detect_sections(SECTIONED_PAPER)
    text = _section_text(SECTIONED_PAPER, boundaries, ("references",), max_chars=5000)
    assert text == ""
