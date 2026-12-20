# -*- coding: utf-8 -*-
"""跨模型一致性校验 —— 用多个独立 LLM 抽取同一篇论文，比对字段一致性

一致性不等于正确性，但多个独立模型从同一原文独立抽取得到相同结论，是正确性的强信号：
  - 一致 → 该字段值可信度高
  - 不一致 → 该字段需要人工精读确认（通常只是少数几个字段）
"""
import logging

from src.agents.extraction_agent import run_extraction, ALL_FIELDS
from eval.grounding import normalize_text, NOT_MENTIONED, _extract_english_tokens

logger = logging.getLogger(__name__)


def _norm_set(value):
    """把字段值规范化为去重后的文本集合（列表按项、字符串按整体）"""
    if isinstance(value, list):
        items = {normalize_text(v) for v in value if normalize_text(v) not in ("", NOT_MENTIONED)}
    else:
        items = {normalize_text(value)} if normalize_text(value) not in ("", NOT_MENTIONED) else set()
    return items


def compare_values(a, b) -> str:
    """比较两个模型对同一字段的值：match / partial / mismatch

    先做文本集比较（处理未提及/完全一致/子集），再做英文术语级 Jaccard
    （兼容中英翻译与改写：术语重合度高视为 match/partial）。
    """
    sa, sb = _norm_set(a), _norm_set(b)
    if not sa and not sb:
        return "match"
    if not sa or not sb:
        return "mismatch"
    if sa == sb:
        return "match"
    if sa.issubset(sb) or sb.issubset(sa):
        return "partial"
    ta, tb = _term_set(a), _term_set(b)
    if ta and tb:
        jaccard = len(ta & tb) / len(ta | tb)
        if jaccard >= 0.6:
            return "match"
        if jaccard >= 0.25:
            return "partial"
    return "mismatch"


def _term_set(value) -> set:
    """值的英文术语集合（小写），用于跨中英文的一致性比较"""
    if isinstance(value, list):
        text = " ".join(str(v) for v in value)
    else:
        text = str(value)
    return {t.lower() for t in _extract_english_tokens(text)}


def cross_check_extraction(paper_text: str, providers=("extraction", "default")) -> dict:
    """用多个 provider 独立抽取同一篇论文并比对一致性，返回逐字段结果与聚合统计"""
    results = {}
    for provider in providers:
        result = run_extraction(paper_text, provider=provider)
        results[provider] = result.get("extraction_result", {})

    if len(results) < 2:
        return {"error": "cross_check 需要至少两个 provider"}

    field_rows = []
    match_count = partial_count = mismatch_count = total = 0
    for category, keys in ALL_FIELDS.items():
        for key in keys:
            a = results[providers[0]].get(category, {}).get(key)
            b = results[providers[1]].get(category, {}).get(key)
            status = compare_values(a, b)
            total += 1
            if status == "match":
                match_count += 1
            elif status == "partial":
                partial_count += 1
            else:
                mismatch_count += 1
            field_rows.append({
                "category": category, "field": key,
                "status": status,
                providers[0]: a,
                providers[1]: b,
            })

    agreement_rate = round((match_count + partial_count) / total, 4) if total else 1.0
    return {
        "providers": list(providers),
        "total_fields": total,
        "match": match_count,
        "partial": partial_count,
        "mismatch": mismatch_count,
        "agreement_rate": agreement_rate,
        "fields": field_rows,
        "disagreements": [r for r in field_rows if r["status"] != "match"],
    }
