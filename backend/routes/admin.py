# -*- coding: utf-8 -*-
"""Admin management routes"""
import logging
import hmac
from fastapi import APIRouter, Request
from pydantic import BaseModel
from typing import Optional

from src.services import database as db
from src.services.data_flow_monitor import data_flow_monitor as dfm, FLOW_LABELS
from backend.i18n import api_error
from src.config import ADMIN_API_KEY

logger = logging.getLogger(__name__)
router = APIRouter()


# === Request models ===

class AdminUpdateUserRequest(BaseModel):
    plan: Optional[str] = None
    is_active: Optional[int] = None
    is_admin: Optional[int] = None
    display_name: Optional[str] = None


# === Auth helpers ===

async def require_admin(request: Request) -> dict:
    """Require intranet admin API key (injected by nginx, independent of user table)"""
    provided = request.headers.get("X-Admin-Key", "")
    if not ADMIN_API_KEY or not provided or not hmac.compare_digest(provided, ADMIN_API_KEY):
        raise api_error(request, 403, "需要管理员权限", "Requires admin privileges")
    return {"role": "admin", "source": "intranet"}


# === Routes ===

@router.get("/dashboard")
async def get_dashboard(request: Request):
    """Get system statistics"""
    await require_admin(request)
    stats = db.get_system_stats()
    return stats


@router.get("/users")
async def list_users(request: Request, keyword: str = ""):
    """List all users with optional search"""
    await require_admin(request)
    users = db.admin_get_all_users(keyword)
    return {"users": users, "total": len(users)}


@router.put("/users/{user_id}")
async def update_user(user_id: str, req: AdminUpdateUserRequest, request: Request):
    """Update user info (plan, status, admin)"""
    await require_admin(request)

    updates = req.model_dump(exclude_none=True)
    user = db.admin_update_user(user_id, **updates)
    if not user:
        raise api_error(request, 404, "用户不存在", "User not found")
    
    logger.info(f"Admin op updated user {user_id}: {updates}")
    dfm.record("admin", "update_user", user_id=user_id, detail=str(updates))
    return {"user": user}


@router.delete("/users/{user_id}")
async def delete_user(user_id: str, request: Request):
    """Delete user and all associated data"""
    await require_admin(request)

    user = db.get_user_by_id(user_id)
    if not user:
        raise api_error(request, 404, "用户不存在", "User not found")
    
    success = db.admin_delete_user(user_id)
    if not success:
        raise api_error(request, 500, "删除用户失败", "Failed to delete user")
    
    logger.info(f"Admin op deleted user {user.get('username')} ({user_id})")
    dfm.record("admin", "delete_user", user_id=user_id, detail=user.get("username", ""))
    return {"message": "User deleted successfully"}


@router.get("/papers")
async def list_papers(request: Request, keyword: str = ""):
    """List all papers with user info"""
    await require_admin(request)
    papers = db.admin_get_all_papers(keyword)
    return {"papers": papers, "total": len(papers)}


@router.delete("/papers/{paper_id}")
async def delete_paper(paper_id: str, request: Request):
    """Delete a paper and its extractions"""
    await require_admin(request)

    paper = db.get_paper_by_id(paper_id)
    if not paper:
        raise api_error(request, 404, "论文不存在", "Paper not found")
    
    success = db.admin_delete_paper(paper_id)
    if not success:
        raise api_error(request, 500, "删除论文失败", "Failed to delete paper")
    
    logger.info(f"Admin op deleted paper {paper.get('title')} ({paper_id})")
    dfm.record("admin", "delete_paper", detail=paper_id)
    return {"message": "Paper deleted successfully"}



class HandlePlanRequestModel(BaseModel):
    status: str


@router.get("/plan-requests")
async def list_plan_requests(request: Request, status: str = ""):
    """列出升级申请"""
    await require_admin(request)
    return {"requests": db.list_plan_requests(status)}


@router.post("/plan-requests/{request_id}/handle")
async def handle_plan_request(request_id: str, req: HandlePlanRequestModel, request: Request):
    """审批升级申请（approved 改套餐 / rejected 拒绝）"""
    await require_admin(request)
    if req.status not in ("approved", "rejected"):
        raise api_error(request, 400, "状态必须为 approved 或 rejected", "status must be approved or rejected")
    updated = db.handle_plan_request(request_id, req.status)
    if not updated:
        raise api_error(request, 404, "升级申请不存在", "Upgrade request not found")
    dfm.record("admin", "handle_plan_request", detail=request_id + " -> " + req.status)
    return {"request": updated}


@router.get("/refunds")
async def list_refund_ledger(request: Request, status: str = "", keyword: str = "",
                             limit: int = 200):
    """退款台账（只读）：退款单列表 + 全量汇总，供运营对账与排查用户申诉"""
    await require_admin(request)
    return {
        "refunds": db.admin_list_refunds(status, keyword, limit),
        "summary": db.admin_refund_summary(),
    }


# === 数据流监控中心 ===

@router.get("/monitor/overview")
async def monitor_overview(request: Request, days: int = 1):
    """数据流总览：按 flow 汇总 count / error / 平均耗时"""
    await require_admin(request)
    days = max(1, min(days, 90))
    overview = dfm.get_overview(days=days)
    return {
        "days": days,
        "flows": FLOW_LABELS,
        "overview": overview,
        "total": sum(item["count"] for item in overview),
        "total_errors": sum(item["error_count"] for item in overview),
    }


@router.get("/monitor/trend")
async def monitor_trend(request: Request, days: int = 14, flows: str = ""):
    """数据流趋势：按日 × flow 的请求量（flows 用逗号分隔过滤）"""
    await require_admin(request)
    days = max(1, min(days, 90))
    flow_list = [f for f in flows.split(",") if f] if flows else None
    trend = dfm.get_trend(days=days, flows=flow_list)
    return {"days": days, "trend": trend}


@router.get("/monitor/events")
async def monitor_events(request: Request, limit: int = 200, flow: str = "", status: str = "", keyword: str = ""):
    """近期数据流事件（可过滤 flow / status / 关键词）"""
    await require_admin(request)
    limit = max(1, min(limit, 1000))
    events = dfm.get_recent_events(limit=limit, flow=flow, status=status, keyword=keyword)
    return {"events": events, "total": len(events)}


@router.get("/monitor/llm")
async def monitor_llm(request: Request, days: int = 7):
    """LLM 调用明细：按（业务流程 × 模型）汇总 token / 成本 / 错误"""
    await require_admin(request)
    days = max(1, min(days, 90))
    breakdown = dfm.get_llm_breakdown(days=days)
    return {
        "days": days,
        "llm": breakdown,
        "total_calls": sum(item["count"] for item in breakdown),
        "total_tokens": sum(item["total_tokens"] for item in breakdown),
        "total_cost": round(sum(item["total_cost"] for item in breakdown), 4),
    }

# === 内容反馈收集（点赞/踩） ===

@router.get("/content-feedback")
async def list_content_feedback(request: Request, module: str = "", reaction: str = "",
                                keyword: str = "", limit: int = 200, offset: int = 0):
    """列出收集到的生成内容点赞/踩反馈，可过滤模块/态度/关键词"""
    await require_admin(request)
    items = db.list_content_feedback(module=module, reaction=reaction,
                                     keyword=keyword, limit=limit, offset=offset)
    return {"feedback": items, "total": len(items)}


@router.get("/content-feedback/stats")
async def content_feedback_stats(request: Request):
    """点赞/踩反馈统计（按模块聚合）"""
    await require_admin(request)
    return db.get_content_feedback_stats()
