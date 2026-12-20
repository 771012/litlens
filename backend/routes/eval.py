# -*- coding: utf-8 -*-
"""评测路由 - AI 生成内容可信度评估 API"""
import asyncio
import logging
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from typing import Optional, List

from src.services.database import (
    get_paper_by_id, get_extraction, get_chat_history, get_chat_session_user_id,
    get_comparison_by_id, get_all_papers,
    save_eval_result, get_eval_results, get_eval_summary,
)
from eval.judges import (
    judge_extraction, judge_comparison, judge_chat,
    judge_consistency, judge_hallucination,
)
from eval.prompts import get_trustworthiness_level
from backend.deps import require_auth
from backend.i18n import api_error, get_lang
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()


# ── 请求模型 ──────────────────────────────────────────────────
class EvalRequest(BaseModel):
    eval_type: str = Field(..., pattern="^(extraction|comparison|chat|consistency|hallucination)$")
    target_id: str = Field(..., description="评测目标 ID（论文ID/对比ID/会话ID）")
    session_id: Optional[str] = Field(None, description="对话会话ID（hallucination模式可选）")
    runs: int = Field(3, ge=2, le=10, description="一致性测试抽取次数")


class BatchEvalRequest(BaseModel):
    eval_type: str = Field("extraction", pattern="^(extraction)$")


# ── 评测端点 ─────────────────────────────────────────────────
@router.post("/evaluate")
async def run_evaluation(request: Request, req: EvalRequest):
    """执行单项评测"""
    user = await require_auth(request)
    user_id = user["id"]

    eval_type = req.eval_type
    target_id = req.target_id

    # 根据评测类型执行不同的评测逻辑
    if eval_type == "extraction":
        paper = get_paper_by_id(target_id)
        if not paper:
            raise api_error(request, 404, "论文不存在", "Paper not found")
        if paper.get("user_id") != user_id:
            raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")

        extraction = get_extraction(target_id)
        if not extraction:
            raise api_error(request, 400, "论文尚未完成结构化抽取", "Paper has not been structurally extracted yet")

        result = await asyncio.to_thread(judge_extraction, paper["title"], extraction)
        result["paper_id"] = target_id
        result["paper_title"] = paper["title"]

    elif eval_type == "comparison":
        comp_record = get_comparison_by_id(target_id)
        if not comp_record:
            raise api_error(request, 404, "对比记录不存在", "Comparison record not found")
        if comp_record.get("user_id") != user_id:
            raise api_error(request, 403, "无权操作此对比记录", "No permission to operate this comparison record")

        comp_result = comp_record["comparison_result"]
        import json
        if isinstance(comp_result, str):
            comp_result = json.loads(comp_result)
        report = comp_result.get("report", "") if isinstance(comp_result, dict) else str(comp_result)
        paper_ids = comp_record["paper_ids"]
        if isinstance(paper_ids, str):
            paper_ids = json.loads(paper_ids)

        result = await asyncio.to_thread(judge_comparison, len(paper_ids), report)
        result["comparison_id"] = target_id

    elif eval_type == "chat":
        owner_id = get_chat_session_user_id(target_id)
        if not owner_id:
            raise api_error(request, 404, "对话会话不存在", "Chat session not found")
        if owner_id != user_id:
            raise api_error(request, 403, "无权操作此会话", "No permission to operate this session")

        history = get_chat_history(target_id)
        if not history:
            raise api_error(request, 404, "对话会话不存在或无历史记录", "Chat session not found or has no history")

        pairs = []
        for i in range(len(history) - 1):
            if history[i]["role"] == "user" and history[i + 1]["role"] == "assistant":
                pairs.append((history[i]["content"], history[i + 1]["content"]))

        if not pairs:
            raise api_error(request, 400, "未找到有效的问答对", "No valid Q&A pairs found")

        # 评测所有问答对并取平均
        results = []
        for query, response in pairs[:5]:  # 最多评测5对
            r = await asyncio.to_thread(judge_chat, query, response)
            results.append(r)

        # 汇总结果
        valid = [r for r in results if "overall" in r and isinstance(r["overall"], (int, float))]
        if valid:
            avg_overall = sum(r["overall"] for r in valid) / len(valid)
            result = {
                "overall": round(avg_overall, 2),
                "pairs_evaluated": len(valid),
                "details": results,
                "trustworthiness": get_trustworthiness_level(avg_overall),
            }
        else:
            result = {
                "overall": 0,
                "pairs_evaluated": 0,
                "error": "评测失败" if get_lang(request) == "zh" else "Evaluation failed",
            }
        result["session_id"] = target_id

    elif eval_type == "consistency":
        paper = get_paper_by_id(target_id)
        if not paper:
            raise api_error(request, 404, "论文不存在", "Paper not found")
        if paper.get("user_id") != user_id:
            raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")

        from src.services.extraction import extract_paper_metadata

        extractions = []
        for i in range(req.runs):
            ext = await asyncio.to_thread(
                extract_paper_metadata, paper["filepath"]
            )
            extractions.append(ext)

        consistency_scores = []
        for i in range(len(extractions) - 1):
            score = await asyncio.to_thread(judge_consistency, extractions[i], extractions[i + 1])
            consistency_scores.append(score)

        valid = [s for s in consistency_scores if "consistency" in s and isinstance(s["consistency"], (int, float))]
        if valid:
            avg_consistency = sum(s["consistency"] for s in valid) / len(valid)
            result = {
                "consistency": round(avg_consistency, 2),
                "runs": req.runs,
                "details": consistency_scores,
                "trustworthiness": get_trustworthiness_level(avg_consistency),
            }
        else:
            result = {
                "consistency": 0,
                "runs": req.runs,
                "error": "评测失败" if get_lang(request) == "zh" else "Evaluation failed",
            }
        result["paper_id"] = target_id

    elif eval_type == "hallucination":
        paper = get_paper_by_id(target_id)
        if not paper:
            raise api_error(request, 404, "论文不存在", "Paper not found")
        if paper.get("user_id") != user_id:
            raise api_error(request, 403, "无权操作此论文", "No permission to operate this paper")

        extraction = get_extraction(target_id)
        if not extraction:
            raise api_error(request, 400, "论文尚未完成结构化抽取", "Paper has not been structurally extracted yet")

        ai_content = ""
        if req.session_id:
            owner_id = get_chat_session_user_id(req.session_id)
            if not owner_id:
                raise api_error(request, 404, "对话会话不存在", "Chat session not found")
            if owner_id != user_id:
                raise api_error(request, 403, "无权操作此会话", "No permission to operate this session")
            history = get_chat_history(req.session_id)
            if history:
                ai_content = "\n".join(msg["content"] for msg in history if msg["role"] == "assistant")

        if not ai_content:
            import json
            ai_content = json.dumps(extraction, ensure_ascii=False)

        result = await asyncio.to_thread(
            judge_hallucination, paper["title"], extraction, ai_content
        )
        result["paper_id"] = target_id

    else:
        raise api_error(request, 400, f"不支持的评测类型: {eval_type}", f"Unsupported evaluation type: {eval_type}")

    # 保存评测结果
    try:
        eval_id = save_eval_result(
            user_id=user_id,
            target_type=eval_type,
            target_id=target_id,
            eval_type=eval_type,
            result=result,
        )
        result["eval_id"] = eval_id
    except Exception as e:
        logger.warning(f"保存评测结果失败: {e}")

    dfm.record("eval", "evaluate", user_id=user_id, detail=eval_type + ":" + target_id,
               meta={"eval_type": eval_type, "target_id": target_id})
    return result


@router.post("/batch")
async def run_batch_evaluation(request: Request, req: BatchEvalRequest):
    """批量评测所有论文的抽取质量"""
    user = await require_auth(request)
    user_id = user["id"]

    papers = get_all_papers(user_id=user_id)
    if not papers:
        dfm.record("eval", "batch", user_id=user_id, detail="no papers")
        return {"evaluated": 0, "results": []}

    results = []
    for paper in papers:
        extraction = get_extraction(paper["id"])
        if not extraction:
            continue

        try:
            result = await asyncio.to_thread(judge_extraction, paper["title"], extraction)
            result["paper_id"] = paper["id"]
            result["paper_title"] = paper["title"]

            try:
                eval_id = save_eval_result(
                    user_id=user_id,
                    target_type="extraction",
                    target_id=paper["id"],
                    eval_type="extraction",
                    result=result,
                )
                result["eval_id"] = eval_id
            except Exception as e:
                logger.warning(f"保存评测结果失败: {e}")

            results.append(result)
        except Exception as e:
            logger.error(f"评测论文 {paper['title']} 失败: {e}")
            continue

    # 汇总统计
    valid = [r for r in results if "overall" in r and isinstance(r["overall"], (int, float))]
    summary = {
        "total": len(results),
        "evaluated": len(valid),
        "average_score": round(sum(r["overall"] for r in valid) / len(valid), 2) if valid else 0,
    }
    if valid:
        summary["trustworthiness"] = get_trustworthiness_level(summary["average_score"])

    dfm.record("eval", "batch", user_id=user_id, detail="papers=" + str(len(papers)), meta=summary)
    return {"summary": summary, "results": results}


@router.get("/results")
async def list_eval_results(
    request: Request,
    target_type: str = "",
    target_id: str = "",
    limit: int = 50,
):
    """查询评测结果历史"""
    user = await require_auth(request)
    user_id = user["id"]

    results = get_eval_results(user_id=user_id, target_type=target_type, target_id=target_id, limit=limit)
    return {"results": results, "total": len(results)}


@router.get("/summary")
async def get_evaluation_summary(request: Request):
    """获取评测概览统计"""
    user = await require_auth(request)
    user_id = user["id"]

    summary = get_eval_summary(user_id=user_id)
    return summary
