# -*- coding: utf-8 -*-
"""多篇对比路由 — RAG 驱动"""
import asyncio
import logging
import json
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

from src.config import COMPARISON_TOTAL_TIMEOUT_SECONDS
from src.services.comparison import compare_papers, is_failed_report
from src.services.database import (
    get_paper_by_id, get_extraction, save_comparison,
    get_comparison_by_id, update_comparison_report, list_comparisons,
    delete_comparison,
    check_quota, increment_usage, get_quota_limit,
)
from src.services.vector_store import get_or_create_collection
from backend.deps import require_auth
from backend.i18n import api_error, get_lang
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()


class ComparisonRequest(BaseModel):
    paper_ids: List[str] = Field(..., min_length=2, max_length=10)


class CitationItem(BaseModel):
    paper_id: str
    paper_title: str
    paper_label: str
    chunk_index: Optional[int] = None
    text: str
    query: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    type: Optional[str] = None
    section: Optional[str] = None
    field: Optional[str] = None
    value: Optional[str] = None


class ComparisonResponse(BaseModel):
    report: Optional[str] = None
    citations: Optional[Dict[str, CitationItem]] = None
    comparison_id: Optional[int] = None
    ai_generated: bool = True


@router.post("/compare", response_model=ComparisonResponse)
async def run_comparison(request: Request, req: ComparisonRequest):
    user = await require_auth(request)
    user_id = user["id"]
    paper_ids = req.paper_ids

    allowed, current, limit = check_quota(user_id, "comparisons_per_day")
    if not allowed:
        dfm.record("comparison", "compare", user_id=user_id, status="error", detail=f"quota {current}/{limit}")
        raise api_error(
            request,
            status_code=429,
            zh=f"今日对比次数已达上限 ({current}/{limit})，升级 Pro 版解锁更多额度",
            en=f"Comparison quota reached today ({current}/{limit}). Upgrade to Pro for more.",
        )
    max_papers = get_quota_limit(user_id, "papers_per_comparison")
    if len(paper_ids) > max_papers:
        raise api_error(
            request,
            status_code=400,
            zh=f"每次最多对比 {max_papers} 篇论文，升级 Pro 版解锁更多额度",
            en=f"Up to {max_papers} papers per comparison. Upgrade to Pro for more.",
        )


    paper_titles = {}
    for pid in paper_ids:
        paper = get_paper_by_id(pid)
        if not paper:
            raise api_error(request, 404, f"论文 {pid[:8]} 不存在", f"Paper {pid[:8]} not found")
        if paper.get("user_id") != user_id:
            raise api_error(request, 403, f"无权操作论文 {pid[:8]}", f"No permission to operate paper {pid[:8]}")
        paper_titles[pid] = paper.get("title", pid[:8])

    for pid in paper_ids:
        if not get_extraction(pid):
            raise api_error(
                request,
                status_code=400,
                zh=f"论文 {paper_titles[pid]} 尚未完成结构化抽取，请先在结构化抽取页执行抽取",
                en=f"Paper {paper_titles[pid]} has not been extracted yet. Please run extraction first.",
            )

    collection = get_or_create_collection()
    for pid in paper_ids:
        try:
            existing = collection.get(where={"$and": [{"user_id": user_id}, {"paper_id": pid}]})
            if not existing or not existing["ids"]:
                raise api_error(
                    request,
                    status_code=400,
                    zh=f"论文 {pid[:8]} 尚未入向量库，请重新上传",
                    en=f"Paper {pid[:8]} is not in the vector store. Please re-upload.",
                )
        except Exception:
            raise api_error(
                request,
                status_code=400,
                zh=f"论文 {pid[:8]} 向量数据不可用，请重新上传",
                en=f"Vector data for paper {pid[:8]} is unavailable. Please re-upload.",
            )

    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(compare_papers, paper_ids, paper_titles, get_lang(request), user_id=user_id),
            timeout=COMPARISON_TOTAL_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.error(f"对比分析超时（>{COMPARISON_TOTAL_TIMEOUT_SECONDS}s）papers={len(paper_ids)}")
        dfm.record("comparison", "compare", user_id=user_id, status="error", detail="timeout papers=" + str(len(paper_ids)))
        raise api_error(request, 500, "对比分析超时，请稍后重试或减少对比论文数量", "Comparison analysis timed out, please retry later or compare fewer papers")
    except Exception as e:
        logger.error(f"对比分析失败: {e}", exc_info=True)
        dfm.record("comparison", "compare", user_id=user_id, status="error", detail="papers=" + str(len(paper_ids)))
        raise api_error(request, 500, "对比分析失败，请稍后重试", "Comparison analysis failed, please try again later")

    if result.get("failed"):
        # 生成失败：不写对比历史、不计入配额，错误结果也不能被后续对比复用
        logger.error(f"对比生成失败: {result.get('error')}")
        dfm.record("comparison", "compare", user_id=user_id, status="error",
                   detail="failed papers=" + str(len(paper_ids)))
        raise api_error(request, 500, "对比分析失败，请稍后重试", "Comparison analysis failed, please try again later")

    try:
        increment_usage(user_id, "comparisons_per_day")
        report = result.get("report", "")
        citations = result.get("citations", {})
        comparison_id = save_comparison(user_id, paper_ids, {"report": report, "citations": citations})
    except Exception as e:
        logger.error(f"对比结果入库失败: {e}", exc_info=True)
        dfm.record("comparison", "compare", user_id=user_id, status="error", detail="papers=" + str(len(paper_ids)))
        raise api_error(request, 500, "对比分析失败，请稍后重试", "Comparison analysis failed, please try again later")

    dfm.record("comparison", "compare", user_id=user_id, detail="papers=" + str(len(paper_ids)),
               meta={"paper_ids": paper_ids, "comparison_id": comparison_id})
    return ComparisonResponse(report=report, citations=citations, comparison_id=comparison_id)


class ComparisonEditRequest(BaseModel):
    report: str


@router.get("/history")
async def list_comparison_history(request: Request):
    """列出当前用户最近的对比历史（生成错误的记录不保留）"""
    user = await require_auth(request)
    records = list_comparisons(user["id"], limit=50)
    items = []
    for rec in records:
        result = rec.get("comparison_result") or {}
        if not rec.get("edited_result") and (
            result.get("failed") or is_failed_report(result.get("report", ""))
        ):
            try:
                delete_comparison(rec["id"])
            except Exception as e:
                logger.warning(f"清理无效对比历史失败: {e}")
            continue
        titles = []
        for pid in rec["paper_ids"]:
            paper = get_paper_by_id(pid)
            titles.append(paper.get("title", pid[:8]) if paper else pid[:8])
        items.append({
            "id": rec["id"],
            "paper_ids": rec["paper_ids"],
            "titles": titles,
            "compare_time": rec["compare_time"],
            "edited": bool(rec.get("edited_result")),
        })
    return {"history": items}


@router.get("/{comparison_id}")
async def get_comparison_detail(request: Request, comparison_id: str):
    """查看单条对比详情"""
    user = await require_auth(request)
    rec = get_comparison_by_id(comparison_id)
    if not rec:
        raise api_error(request, 404, "对比记录不存在", "Comparison record not found")
    if rec.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权查看此对比", "No permission to view this comparison")
    result = json.loads(rec["comparison_result"]) if isinstance(rec["comparison_result"], str) else rec["comparison_result"]
    return {
        "id": rec["id"],
        "paper_ids": json.loads(rec["paper_ids"]) if isinstance(rec["paper_ids"], str) else rec["paper_ids"],
        "report": result.get("report", ""),
        "citations": result.get("citations", {}),
        "edited_result": rec.get("edited_result") or "",
        "edited_at": rec.get("edited_at") or "",
        "compare_time": rec.get("compare_time"),
        "ai_generated": True,
    }


@router.put("/{comparison_id}")
async def update_comparison_report_route(request: Request, comparison_id: str, req: ComparisonEditRequest):
    """保存编辑后的整篇对比报告"""
    user = await require_auth(request)
    rec = get_comparison_by_id(comparison_id)
    if not rec:
        raise api_error(request, 404, "对比记录不存在", "Comparison record not found")
    if rec.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权编辑此对比", "No permission to edit this comparison")
    if not req.report.strip():
        raise api_error(request, 400, "报告内容不能为空", "Report content cannot be empty")
    update_comparison_report(comparison_id, req.report)
    dfm.record("comparison", "update_report", user_id=user["id"], detail=str(comparison_id))
    return {"id": comparison_id, "saved": True}


@router.delete("/{comparison_id}")
async def delete_comparison_record(request: Request, comparison_id: str):
    """删除一条对比历史记录"""
    user = await require_auth(request)
    rec = get_comparison_by_id(comparison_id)
    if not rec:
        raise api_error(request, 404, "对比记录不存在", "Comparison record not found")
    if rec.get("user_id") != user["id"]:
        raise api_error(request, 403, "无权删除此对比", "No permission to delete this comparison")
    delete_comparison(comparison_id)
    dfm.record("comparison", "delete", user_id=user["id"], detail=str(comparison_id))
    return {"id": comparison_id, "deleted": True}
