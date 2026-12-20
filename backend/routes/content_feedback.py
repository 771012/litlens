# -*- coding: utf-8 -*-
"""生成内容点赞/踩反馈 API（对比 / 对话 / 结构化抽取）"""
import logging
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.rates import limiter
from backend.deps import require_auth
from backend.i18n import api_error
from src.services import database as db
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()


class ContentFeedbackRequest(BaseModel):
    module: str = Field(..., min_length=1, max_length=20)
    target_id: str = Field(..., min_length=1, max_length=100)
    reaction: str = Field(..., min_length=1, max_length=10)
    feedback_text: str = Field(default="", max_length=1000)


@router.post("")
@limiter.limit("20/minute")
async def submit_content_feedback(request: Request, req: ContentFeedbackRequest):
    """提交/更新用户对生成内容的点赞或踩（feedback_text 可选，非强制）。"""
    user = await require_auth(request)
    record = db.save_content_feedback(
        user_id=user["id"],
        module=req.module,
        target_id=req.target_id,
        reaction=req.reaction,
        feedback_text=req.feedback_text.strip(),
    )
    if record is None:
        raise api_error(
            request,
            400,
            "反馈参数不合法（模块或态度无效）",
            "Invalid feedback parameters (invalid module or reaction)",
        )
    dfm.record("feedback", "content_feedback", user_id=user["id"],
               detail=req.module + ":" + req.reaction)
    return {"success": True, "feedback": record}


@router.get("")
async def get_content_feedback(request: Request, module: str, target_id: str):
    """查询当前用户对某条生成内容的反馈状态（未反馈返回 null）。"""
    user = await require_auth(request)
    record = db.get_content_feedback(user["id"], module, target_id)
    return {"success": True, "feedback": record}


@router.delete("")
async def remove_content_feedback(request: Request, module: str, target_id: str):
    """删除当前用户对某条生成内容的点赞/踩反馈。"""
    user = await require_auth(request)
    db.delete_content_feedback(user["id"], module, target_id)
    dfm.record("feedback", "content_feedback_remove", user_id=user["id"],
               detail=module + ":" + target_id)
    return {"success": True}
