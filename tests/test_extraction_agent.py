# -*- coding: utf-8 -*-
"""extraction_agent known_fields 与 provider 测试"""
import inspect
import json
import pytest
from unittest.mock import patch

from src.agents.extraction_agent import (
    run_extraction,
    _fast_extraction,
    _extract_single_chunk,
    _apply_known_fields,
    _metadata_exclusion_note,
    _is_likely_hallucination,
    _extract_english_terms,
    _filter_hallucinations,
    _parse_json_response,
    _coerce_schema,
    _effective_field_structure,
    ALL_FIELDS,
    EXTRACTION_SYSTEM_PROMPT,
    EXTRACTION_RESPONSE_FORMAT,
    REPAIR_PROMPT,
)

EMPTY_SCHEMA = {
    "基础信息": {"title": "未提及", "authors": "未提及", "year": "未提及", "task_direction": "未提及"},
    "核心技术": {"model_architecture": "未提及", "algorithm_idea": "未提及", "improvement": "未提及"},
    "实验配置": {"datasets": "未提及", "experiment_env": "未提及", "metrics": "未提及"},
    "对比基准": {"baselines": "未提及", "comparison_models": "未提及", "ablation_conclusion": "未提及"},
    "论文短板": {"limitations": "未提及", "unsolved_problems": "未提及", "optimization_direction": "未提及"},
}


@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_injects_known_fields(mock_llm):
    mock_llm.return_value = json.dumps(EMPTY_SCHEMA, ensure_ascii=False)
    result = run_extraction(
        "short paper text",
        known_fields={"title": "PDF Title", "authors": "PDF Author", "year": "2023"},
    )
    data = result["extraction_result"]
    assert data["基础信息"]["title"] == "PDF Title"
    assert data["基础信息"]["authors"] == "PDF Author"
    assert data["基础信息"]["year"] == "2023"


@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_uses_extraction_provider(mock_llm):
    mock_llm.return_value = json.dumps(EMPTY_SCHEMA, ensure_ascii=False)
    run_extraction("short paper text")
    _, kwargs = mock_llm.call_args
    assert kwargs["provider"] == "extraction"


def test_metadata_exclusion_note_empty_when_nothing_provided():
    assert _metadata_exclusion_note({}) == ""
    assert _metadata_exclusion_note({"title": ""}) == ""


def test_metadata_exclusion_note_only_provided_fields():
    note = _metadata_exclusion_note({"title": "T"})
    assert "title" in note
    assert "authors" not in note
    assert "year" not in note


@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_prompt_excludes_only_provided(mock_llm):
    mock_llm.return_value = json.dumps(EMPTY_SCHEMA, ensure_ascii=False)
    run_extraction("short paper text", known_fields={"title": "PDF Title"})
    system_prompt = mock_llm.call_args.args[0][0]["content"]
    idx = system_prompt.find("【重要】")
    exclusion = system_prompt[idx:] if idx >= 0 else ""
    assert "title" in exclusion
    assert "authors" not in exclusion
    assert "year" not in exclusion


@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_prompt_forbids_authors_when_provided(mock_llm):
    mock_llm.return_value = json.dumps(EMPTY_SCHEMA, ensure_ascii=False)
    run_extraction(
        "short paper text",
        known_fields={"title": "PDF Title", "authors": "PDF Author", "year": "2023"},
    )
    system_prompt = mock_llm.call_args.args[0][0]["content"]
    assert "请勿提取" in system_prompt
    assert "authors" in system_prompt


def test_extract_english_terms_keeps_underscore_identifiers():
    terms = _extract_english_terms("B_crit(L) 与 S_min 和 C_min 相关")
    assert "B_crit" in terms
    assert "S_min" in terms
    assert "C_min" in terms


def test_hallucination_filter_accepts_flattened_subscript_notation():
    # 回归：PDF 下标常被拍平成 Bcrit/Smin/Cmin，归一化匹配后不应误杀
    value = (
        "提出损失函数L(N,D)的四参数拟合公式；推导临界批大小B_crit(L)与损失的幂律关系；"
        "给出训练步数S_min(S)与计算量C_min(C)的换算公式"
    )
    paper_text = (
        "we fit a four-parameter loss L(N,D), derive the critical batch size Bcrit(L), "
        "and give the step Smin and compute Cmin to reduce cost."
    )
    assert not _is_likely_hallucination(value, paper_text)


def test_hallucination_filter_still_rejects_invented_terms():
    value = "使用了虚构的Xyznova网络和QwerzNet架构以及Kascade数据集的组合"
    paper_text = "we propose a simple model on standard datasets with baseline results."
    assert _is_likely_hallucination(value, paper_text)


def test_filter_hallucinations_keeps_flattened_notation_field():
    data = {"核心技术": {"improvement": "提出B_crit(S_min)与C_min的幂律换算公式"}}
    paper_text = "we derive Bcrit and the Smin/Cmin tradeoff equations."
    out = _filter_hallucinations(data, paper_text)
    assert out["核心技术"]["improvement"] != "未提及"


def test_apply_known_fields_overrides():
    data = {"基础信息": {"title": "未提及", "task_direction": "NLP"}}
    out = _apply_known_fields(data, {"title": "PDF Title", "year": "2023"})
    assert out["基础信息"]["title"] == "PDF Title"
    assert out["基础信息"]["year"] == "2023"
    assert out["基础信息"]["task_direction"] == "NLP"

def test_extraction_prompt_authors_location_guidance():
    assert "Abstract" in EXTRACTION_SYSTEM_PROMPT
    assert "Introduction" in EXTRACTION_SYSTEM_PROMPT
    assert "作者列表" in EXTRACTION_SYSTEM_PROMPT


# === 自定义 schema（模板抽取）测试 ===

@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_uses_custom_schema_prompt(mock_llm):
    mock_llm.return_value = json.dumps(
        {"自定义分类": {"my_field": "自定义字段值"}}, ensure_ascii=False
    )
    schema = {"自定义分类": {"my_field": "自定义字段说明"}}
    run_extraction("short paper text", schema=schema)
    system_prompt = mock_llm.call_args.args[0][0]["content"]
    assert "自定义分类" in system_prompt
    assert "my_field" in system_prompt
    assert "自定义字段说明" in system_prompt


@patch("src.agents.extraction_agent.chat_completion")
def test_long_extraction_keeps_custom_schema_fields(mock_llm):
    mock_llm.return_value = json.dumps(
        {"自定义分类": {"my_field": "自定义字段值"}}, ensure_ascii=False
    )
    schema = {"自定义分类": {"my_field": "自定义字段说明"}}
    result = run_extraction("long paper text " * 2000, schema=schema)
    data = result["extraction_result"]
    assert data["自定义分类"]["my_field"] == "自定义字段值"


def test_effective_field_structure_from_schema():
    schema = {"A": {"x": "d1", "y": "d2"}, "B": {"z": "d3"}}
    assert _effective_field_structure(schema) == {"A": ["x", "y"], "B": ["z"]}
    assert _effective_field_structure(None) is ALL_FIELDS


def test_custom_schema_prompt_keeps_anti_hallucination_rules():
    from src.agents.extraction_agent import _build_prompt_from_schema
    schema = {"自定义分类": {"my_field": "自定义字段说明"}}
    prompt = _build_prompt_from_schema(schema)
    assert "需要提取的字段如下：" in prompt
    assert "严禁编造" in prompt
    assert "再次强调" in prompt
    assert "自定义分类" in prompt
    assert "my_field" in prompt
    assert "基础信息" not in prompt


# === JSON mode / 解析 / 结构收敛 测试 ===

@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_uses_json_mode(mock_llm):
    mock_llm.return_value = json.dumps(EMPTY_SCHEMA, ensure_ascii=False)
    run_extraction("short paper text")
    _, kwargs = mock_llm.call_args
    assert kwargs["response_format"] == {"type": "json_object"}
    assert kwargs["provider"] == "extraction"


@patch("src.agents.extraction_agent.chat_completion")
def test_long_extraction_uses_json_mode(mock_llm):
    mock_llm.return_value = json.dumps(EMPTY_SCHEMA, ensure_ascii=False)
    run_extraction("long paper text " * 2000)
    assert mock_llm.call_count > 0
    for call in mock_llm.call_args_list:
        _, kwargs = call
        assert kwargs["response_format"] == {"type": "json_object"}


def test_parse_json_response_plain():
    data = {"基础信息": {"title": "T"}}
    assert _parse_json_response(json.dumps(data, ensure_ascii=False)) == data


def test_parse_json_response_fenced():
    data = {"基础信息": {"title": "T"}}
    raw = "```json\n" + json.dumps(data, ensure_ascii=False) + "\n```"
    assert _parse_json_response(raw) == data


def test_parse_json_response_surrounding_text():
    data = {"基础信息": {"title": "T"}}
    raw = "好的，以下是抽取结果：\n" + json.dumps(data, ensure_ascii=False) + "\n希望对你有帮助。"
    assert _parse_json_response(raw) == data


def test_parse_json_response_rejects_non_dict():
    with pytest.raises(ValueError):
        _parse_json_response("[1, 2, 3]")


def test_parse_json_response_rejects_garbage():
    with pytest.raises(ValueError):
        _parse_json_response("not json at all")


def test_coerce_schema_fills_missing_and_coerces():
    raw = {
        "基础信息": {"title": None, "year": 2023, "task_direction": ""},
        "核心技术": "not a dict",
        "实验配置": {"datasets": ["DS-A", None, ""], "metrics": [{"a": 1}]},
    }
    out = _coerce_schema(raw, ALL_FIELDS)
    assert out["基础信息"]["title"] == "未提及"
    assert out["基础信息"]["year"] == "2023"
    assert out["基础信息"]["task_direction"] == "未提及"
    assert out["基础信息"]["authors"] == "未提及"
    assert out["核心技术"] == {
        "model_architecture": "未提及", "algorithm_idea": "未提及", "improvement": "未提及",
    }
    assert out["实验配置"]["datasets"] == ["DS-A"]
    assert out["实验配置"]["metrics"] == [str({"a": 1})]
    assert out["实验配置"]["experiment_env"] == "未提及"


@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_repairs_invalid_json(mock_llm):
    mock_llm.side_effect = [
        "这不是 JSON",
        json.dumps(EMPTY_SCHEMA, ensure_ascii=False),
    ]
    result = run_extraction("short paper text")
    assert result["extraction_error"] is False
    assert mock_llm.call_count == 2
    repair_user = mock_llm.call_args_list[1].args[0][-1]["content"]
    assert REPAIR_PROMPT in repair_user


@patch("src.agents.extraction_agent.chat_completion")
def test_fast_extraction_parse_error_when_repair_fails(mock_llm):
    mock_llm.side_effect = ["bad", "still bad"]
    result = run_extraction("short paper text")
    assert result["extraction_error"] is True
    assert result["extraction_result"]["parse_error"] is True
    assert mock_llm.call_count == 2


def test_extraction_prompt_requires_chinese_output():
    """统一中文：字段值必须中文，专有名词保留英文原文"""
    assert "所有字段值统一用中文表述" in EXTRACTION_SYSTEM_PROMPT
    assert "保留英文原文" in EXTRACTION_SYSTEM_PROMPT


def test_extraction_pipeline_has_no_language_switch():
    """抽取输出语言固定中文，链路不再暴露 lang 开关"""
    for func in (run_extraction, _fast_extraction, _extract_single_chunk):
        assert "lang" not in inspect.signature(func).parameters
