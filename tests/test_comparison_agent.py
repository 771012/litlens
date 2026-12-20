# -*- coding: utf-8 -*-
"""comparison_agent 结构化 + 列生成/分析测试（方案 C 列式生成）"""
from unittest.mock import patch

from src.agents.comparison_agent import (
    load_structured,
    _build_structured_context,
    generate_paper_columns,
    generate_analysis,
    build_table_markdown,
    relabel_neutral_refs,
    _parse_column,
    build_comparison_graph,
    run_comparison,
)
from src.config import TABLE_DIMENSIONS


def _column_response(lang="zh"):
    lines = ["===COLUMN_START==="]
    for dim in TABLE_DIMENSIONS:
        lines.append(f"### {dim}")
        lines.append(f"{dim} 的内容 [X1]")
    lines.append("===COLUMN_END===")
    return "\n".join(lines)


@patch("src.agents.comparison_agent.get_extraction")
def test_load_structured(mock_get):
    mock_get.side_effect = lambda pid: {"基本信息": {}} if pid == "p1" else None
    out = load_structured({"paper_ids": ["p1", "p2"]})
    assert out["structured_profiles"]["p1"] is not None
    assert out["structured_profiles"]["p2"] is None


def test_build_structured_context():
    profiles = {
        "p1": {
            "基本信息": {"title": "Paper A", "year": "2023", "task_direction": "NLP"},
            "技术方法": {"model_architecture": "Transformer"},
        }
    }
    text = _build_structured_context(profiles, {"p1": "Paper A"})
    assert "Transformer" in text
    assert "Paper A" in text


@patch("src.agents.comparison_agent.chat_completion")
def test_generate_paper_columns_single_paper(mock_llm):
    mock_llm.return_value = _column_response()
    state = {
        "paper_ids": ["p1"],
        "paper_titles": {"p1": "Paper A"},
        "retrieved_chunks": {"p1": [{"citation_id": "A1", "chunk_index": 1, "query": "q", "text": "chunk text"}]},
        "structured_profiles": {"p1": {"基本信息": {"title": "Paper A"}}},
    }
    out = generate_paper_columns(state)
    assert mock_llm.call_count == 1
    _, kwargs = mock_llm.call_args
    assert kwargs["provider"] == "comparison"
    assert kwargs["flow"] == "comparison_column"
    assert out["paper_columns"]["p1"]["研究任务/方向"].startswith("研究任务/方向 的内容")
    assert "| 维度 | A. Paper A |" in out["table"]
    user_msg = mock_llm.call_args.args[0][1]["content"]
    assert "chunk text" in user_msg


@patch("src.agents.comparison_agent.chat_completion")
def test_generate_analysis_uses_assembled_table(mock_llm):
    mock_llm.return_value = "## 核心分析结论\n共识 [A1]\n\n## Research Gap 分析\n### 未解决的问题\n无"
    state = {
        "paper_ids": ["p1"],
        "paper_titles": {"p1": "Paper A"},
        "table": "| 维度 | A. Paper A |\n| --- | --- |\n| 研究任务/方向 | 内容 [A1] |",
        "structured_profiles": {"p1": None},
    }
    out = generate_analysis(state)
    assert "核心分析结论" in out["analysis"]
    user_msg = mock_llm.call_args.args[0][1]["content"]
    assert "| 维度 | A. Paper A |" in user_msg
    _, kwargs = mock_llm.call_args
    assert kwargs["flow"] == "comparison"


def test_generate_analysis_skips_when_table_empty():
    out = generate_analysis({"table": "", "paper_titles": {}})
    assert out["analysis"] == ""


def test_parse_column_with_markers():
    cells = _parse_column(_column_response(), "zh")
    assert set(cells) == set(TABLE_DIMENSIONS)
    assert cells["使用数据集"].startswith("使用数据集 的内容")


def test_parse_column_tolerates_echo_and_inline_values():
    """提示词回显（空内容）不覆盖真实内容；带序号/加粗/行内值也能解析"""
    response = (
        "===COLUMN_START===\n"
        "1. 研究任务/方向\n2. 模型架构创新\n"
        "### **研究任务/方向**：多模态检索 [X1]\n"
        "### 模型架构创新\nTransformer 变体 [X2]\n"
        "===COLUMN_END==="
    )
    cells = _parse_column(response, "zh")
    assert cells["研究任务/方向"] == "多模态检索 [X1]"
    assert cells["模型架构创新"] == "Transformer 变体 [X2]"
    assert cells["使用数据集"] == ""


def test_parse_column_without_markers_falls_back_to_whole_text():
    cells = _parse_column("### 评测指标\nF1 [X1]", "zh")
    assert cells["评测指标"] == "F1 [X1]"


def test_build_table_markdown_rewrites_labels():
    columns = {
        "p1": {"研究任务/方向": "任务一 [X1]", "使用数据集": "数据集一"},
        "p2": {"研究任务/方向": "任务二 [X2]"},
    }
    table = build_table_markdown(columns, {"p1": "Paper A", "p2": "Paper B"}, "zh")
    assert "| 维度 | A. Paper A | B. Paper B |" in table
    assert "任务二 [B2]" in table
    assert "原文未提及" in table  # 缺失维度补默认值
    assert "[X" not in table


def test_relabel_neutral_refs():
    assert relabel_neutral_refs("a [X1] b [X-S2]", "C") == "a [C1] b [C-S2]"
    assert relabel_neutral_refs("a [X1]", "X") == "a [X1]"
    assert relabel_neutral_refs("a [A1]", "C") == "a [A1]"


def test_graph_includes_paper_column_nodes():
    graph = build_comparison_graph()
    nodes = list(graph.get_graph().nodes.keys())
    assert "load_structured" in nodes
    assert "generate_paper_columns" in nodes
    assert "generate_analysis" in nodes


@patch("src.agents.comparison_agent.get_extraction")
def test_load_structured_builds_structured_citations(mock_get):
    mock_get.side_effect = lambda pid: {
        "基本信息": {"title": "Paper A", "year": "2023"},
        "技术方法": {"model_architecture": "Transformer"},
    } if pid == "p1" else None
    out = load_structured({"paper_ids": ["p1", "p2"], "paper_titles": {"p1": "Paper A"}})
    assert "A-S1" in out["structured_context"]
    assert "Transformer" in out["structured_context"]
    cites = out["structured_citations"]
    assert cites["A-S1"]["type"] == "structured"
    assert cites["A-S1"]["section"] == "基本信息"
    assert cites["A-S1"]["field"] == "title"
    assert cites["A-S2"]["field"] == "year"
    assert cites["A-S3"]["field"] == "model_architecture"


@patch("src.agents.comparison_agent.build_comparison_graph")
def test_run_comparison_merges_citations(mock_build):
    fake = mock_build.return_value
    fake.invoke.return_value = {
        "table": "| t |",
        "final_report": "report",
        "citations": {"A1": {"type": "quote"}},
        "structured_citations": {"A-S1": {"type": "structured"}},
    }
    out = run_comparison(["p1", "p2"], {"p1": "P1", "p2": "P2"})
    assert out["citations"]["A1"]["type"] == "quote"
    assert out["citations"]["A-S1"]["type"] == "structured"
    assert out["final_report"] == "report"


@patch("src.agents.comparison_agent.get_extraction")
def test_load_structured_skips_english_placeholder(mock_get):
    """历史英文模式落库的 "Not mentioned" 不应被当成有效字段生成引用"""
    mock_get.side_effect = lambda pid: {
        "基本信息": {"title": "Paper A", "year": "Not mentioned", "authors": "未提及"},
    } if pid == "p1" else None
    out = load_structured({"paper_ids": ["p1"], "paper_titles": {"p1": "Paper A"}})
    cites = out["structured_citations"]
    assert list(cites.keys()) == ["A-S1"]
    assert cites["A-S1"]["field"] == "title"
    assert "Not mentioned" not in out["structured_context"]
    assert "未提及" not in out["structured_context"]
