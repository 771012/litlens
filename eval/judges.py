# -*- coding: utf-8 -*-
"""LLM-as-Judge 评测实现 —— AI 生成内容可信度评估"""
import json
import re
import logging
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.services.llm_client import chat_completion
from eval.prompts import (
    EXTRACTION_JUDGE_PROMPT,
    COMPARISON_JUDGE_PROMPT,
    CHAT_JUDGE_PROMPT,
    CONSISTENCY_PROMPT,
    HALLUCINATION_PROMPT,
    get_trustworthiness_level,
)

logger = logging.getLogger(__name__)

# ── 默认评分（LLM 调用失败时使用）─────────────────────────────
DEFAULT_ERROR_RESULT = {
    "error": "llm_call_failed",
    "overall": 0,
    "confidence": 0,
    "strengths": "",
    "weaknesses": "评测过程中 LLM 调用失败",
}


def _extract_json_block(text: str) -> Optional[str]:
    """从 LLM 响应中提取 JSON 文本块"""
    # 尝试 ```json ... ```
    match = re.search(r"```json\s*\n?(.*?)\n?```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    # 尝试 ``` ... ```
    match = re.search(r"```\s*\n?(.*?)\n?```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    # 尝试直接找 { ... }
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return match.group(0).strip()
    return None


def _parse_judge_response(response: str) -> dict:
    """解析 Judge LLM 的 JSON 响应，支持多种容错策略"""
    if not response or not response.strip():
        return {"error": "empty_response", "raw": ""}

    json_str = _extract_json_block(response)
    if not json_str:
        return {"error": "no_json_found", "raw": response[:500]}

    try:
        result = json.loads(json_str)
        return result
    except json.JSONDecodeError:
        # 尝试修复常见问题：尾部逗号
        fixed = re.sub(r",\s*([}\]])", r"\1", json_str)
        try:
            result = json.loads(fixed)
            return result
        except json.JSONDecodeError:
            logger.error(f"JSON 解析失败，原始内容: {json_str[:300]}")
            return {"error": "json_parse_failed", "raw": response[:500]}


def _call_judge(messages: list, temperature: float = 0.1) -> dict:
    """统一的 Judge LLM 调用入口"""
    try:
        response = chat_completion(messages, temperature=temperature, flow="eval")
        return _parse_judge_response(response)
    except Exception as exc:
        logger.error(f"Judge LLM 调用失败: {exc}")
        return {**DEFAULT_ERROR_RESULT, "raw": str(exc)}


def _enrich_result(result: dict, eval_type: str) -> dict:
    """为评测结果添加可信度等级和类型标记"""
    result["eval_type"] = eval_type
    if "overall" in result and isinstance(result["overall"], (int, float)):
        level_info = get_trustworthiness_level(float(result["overall"]))
        result["trustworthiness"] = level_info
    elif "consistency" in result and isinstance(result["consistency"], (int, float)):
        level_info = get_trustworthiness_level(float(result["consistency"]))
        result["trustworthiness"] = level_info
    elif "hallucination_score" in result and isinstance(result["hallucination_score"], (int, float)):
        level_info = get_trustworthiness_level(float(result["hallucination_score"]))
        result["trustworthiness"] = level_info
    return result


# ── 1. 结构化抽取评测 ──────────────────────────────────────────
def judge_extraction(paper_title: str, extraction_result: dict) -> dict:
    """评估结构化抽取质量

    Args:
        paper_title: 论文标题
        extraction_result: 抽取结果字典

    Returns:
        包含评分和可信度等级的字典
    """
    extraction_json = json.dumps(extraction_result, ensure_ascii=False, indent=2)

    prompt = EXTRACTION_JUDGE_PROMPT.format(
        paper_title=paper_title,
        extraction_result=extraction_json,
    )

    messages = [
        {"role": "system", "content": "你是一位专业的学术论文分析质量评审专家。"},
        {"role": "user", "content": prompt},
    ]

    result = _call_judge(messages)
    return _enrich_result(result, "extraction")


# ── 2. 多篇对比评测 ────────────────────────────────────────────
def judge_comparison(paper_count: int, comparison_report: str) -> dict:
    """评估多篇对比报告质量

    Args:
        paper_count: 参与对比的论文数量
        comparison_report: 对比报告 Markdown 文本

    Returns:
        包含评分和可信度等级的字典
    """
    prompt = COMPARISON_JUDGE_PROMPT.format(
        paper_count=paper_count,
        comparison_report=comparison_report,
    )

    messages = [
        {"role": "system", "content": "你是一位专业的学术对比分析质量评审专家。"},
        {"role": "user", "content": prompt},
    ]

    result = _call_judge(messages)
    return _enrich_result(result, "comparison")


# ── 3. 对话回答评测 ────────────────────────────────────────────
def judge_chat(user_query: str, ai_response: str) -> dict:
    """评估对话回答质量

    Args:
        user_query: 用户问题
        ai_response: AI 回答

    Returns:
        包含评分和可信度等级的字典
    """
    prompt = CHAT_JUDGE_PROMPT.format(
        user_query=user_query,
        ai_response=ai_response,
    )

    messages = [
        {"role": "system", "content": "你是一位专业的对话质量评审专家。"},
        {"role": "user", "content": prompt},
    ]

    result = _call_judge(messages)
    return _enrich_result(result, "chat")


# ── 4. 一致性评测 ──────────────────────────────────────────────
def judge_consistency(extraction_1: dict, extraction_2: dict) -> dict:
    """评估两次抽取的一致性

    Args:
        extraction_1: 第一次抽取结果
        extraction_2: 第二次抽取结果

    Returns:
        一致性评分结果
    """
    ext1_json = json.dumps(extraction_1, ensure_ascii=False, indent=2)
    ext2_json = json.dumps(extraction_2, ensure_ascii=False, indent=2)

    prompt = CONSISTENCY_PROMPT.format(
        extraction_1=ext1_json,
        extraction_2=ext2_json,
    )

    messages = [
        {"role": "system", "content": "你是一位专业的一致性检查专家。"},
        {"role": "user", "content": prompt},
    ]

    result = _call_judge(messages)
    return _enrich_result(result, "consistency")


# ── 5. 幻觉检测 ────────────────────────────────────────────────
def judge_hallucination(
    paper_title: str,
    extraction_data: dict,
    ai_content: str,
) -> dict:
    """检测 AI 生成内容中的幻觉

    Args:
        paper_title: 论文标题
        extraction_data: 论文抽取的结构化数据（作为参考真值）
        ai_content: 待检查的 AI 生成内容（对话回答或对比报告）

    Returns:
        幻觉检测结果
    """
    extraction_json = json.dumps(extraction_data, ensure_ascii=False, indent=2)

    prompt = HALLUCINATION_PROMPT.format(
        paper_title=paper_title,
        extraction_data=extraction_json,
        ai_content=ai_content,
    )

    messages = [
        {"role": "system", "content": "你是一位学术内容真实性检查专家。"},
        {"role": "user", "content": prompt},
    ]

    result = _call_judge(messages)
    return _enrich_result(result, "hallucination")
