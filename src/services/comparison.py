# -*- coding: utf-8 -*-
"""多篇文献横向对比服务 - RAG 驱动"""
import hashlib
import json
import logging

from src.config import COMPARISON_RESULT_CACHE_ENABLED
from src.services.database import (
    get_paper_by_id,
    get_cached_comparison,
    save_cached_comparison,
    delete_cached_comparison,
)
from src.services.data_flow_monitor import data_flow_monitor
from src.services.paper_signature import paper_signature as _paper_signature

logger = logging.getLogger(__name__)


def _comparison_cache_key(paper_ids: list[str], lang: str, user_id: str) -> str:
    """集合级缓存键：排序后的论文集合 + 各自内容签名 + 语言 + 用户。"""
    payload = {
        "paper_ids": sorted(set(paper_ids)),
        "signatures": {pid: _paper_signature(pid) for pid in paper_ids},
        "lang": lang,
        "user_id": user_id,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


_COMPARISON_FAILURE_MARKERS = ("对比分析生成失败", "Comparison analysis failed")

_REPORT_SKELETON_LINES = frozenset({
    "# 多篇文献横向对比报告",
    "# Multi-Paper Horizontal Comparison Report",
    "**参与对比的论文：**",
    "**Papers compared:**",
    "---",
    "## 对比表格",
    "## 深度分析报告",
    "## Comparison Table",
    "## In-Depth Analysis",
})


def is_failed_report(report: str) -> bool:
    """判断对比报告是否为失败/空壳结果

    失败结果不得写入对比历史，也不得进入结果缓存，
    否则后续对比会复用这次生成错误的内容。
    """
    text = (report or "").strip()
    if not text:
        return True
    if text.startswith(_COMPARISON_FAILURE_MARKERS):
        return True
    meaningful = [
        line.strip() for line in text.splitlines()
        if line.strip()
        and line.strip() not in _REPORT_SKELETON_LINES
        and not line.strip().startswith("- ")
    ]
    return not meaningful


def _purge_comparison_cache(cache_key: str | None) -> None:
    """作废指定的对比结果缓存（失败结果不得被后续对比复用）"""
    if not cache_key:
        return
    try:
        delete_cached_comparison(cache_key)
    except Exception as exc:
        logger.warning("Comparison cache purge skipped (fail-open): %s", exc)


def compare_papers(
    paper_ids: list[str],
    paper_titles: dict = None,
    lang: str = "zh",
    user_id: str = "",
) -> dict:
    """对多篇论文执行 RAG 驱动的横向对比分析

    方案 A：相同论文集合（内容未变）再次对比时直接复用整份缓存结果，
    跳过整个流水线，零 token 消耗。

    Returns:
        {"report": str, "citations": dict, "failed": bool}
    """
    titles = paper_titles or {}
    for pid in paper_ids:
        if pid not in titles:
            paper = get_paper_by_id(pid)
            titles[pid] = paper["title"] if paper else pid[:8]

    cache_key = None
    cached = None
    if COMPARISON_RESULT_CACHE_ENABLED:
        try:
            cache_key = _comparison_cache_key(paper_ids, lang, user_id)
            cached = get_cached_comparison(cache_key)
        except Exception as exc:
            logger.warning("Comparison cache read skipped (fail-open): %s", exc)
            cache_key = None
            cached = None
        if cached and is_failed_report(cached.get("report", "")):
            logger.warning("Discard invalid comparison cache papers=%s user=%s", paper_ids, user_id)
            data_flow_monitor.record("comparison_cache", "invalid", user_id=user_id, detail=str(paper_ids))
            _purge_comparison_cache(cache_key)
            cached = None
        if cached:
            logger.info("Comparison result cache hit papers=%s user=%s", paper_ids, user_id)
            data_flow_monitor.record("comparison_cache", "hit", user_id=user_id, detail=str(paper_ids))
            return {"report": cached["report"], "citations": cached["citations"], "failed": False}

    try:
        from src.agents.comparison_agent import run_comparison

        result = run_comparison(
            paper_ids=paper_ids,
            paper_titles=titles,
            lang=lang,
            user_id=user_id,
        )
        report = result.get("final_report", "")
        citations = result.get("citations", {})
        if is_failed_report(report):
            logger.error("Comparison report empty/invalid papers=%s user=%s", paper_ids, user_id)
            _purge_comparison_cache(cache_key)
            return {"report": report, "citations": {}, "failed": True, "error": "empty report"}
        if cache_key:
            try:
                save_cached_comparison(cache_key, sorted(set(paper_ids)), lang, report, citations)
            except Exception as exc:
                logger.warning("Comparison cache write skipped (fail-open): %s", exc)
            data_flow_monitor.record("comparison_cache", "miss", user_id=user_id, detail="cached")
    except Exception as exc:
        logger.error(f"Comparison agent failed: {exc}")
        _purge_comparison_cache(cache_key)
        nl = chr(10)
        if lang == "en":
            report = "Comparison analysis failed: " + str(exc) + nl + nl + "Please check the LLM API configuration."
        else:
            report = "对比分析生成失败: " + str(exc) + nl + nl + "请检查 LLM API 配置。"
        return {"report": report, "citations": {}, "failed": True, "error": str(exc)}

    return {"report": report, "citations": citations, "failed": False}
