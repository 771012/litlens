# -*- coding: utf-8 -*-
"""Agent对话 API"""
import uuid
import json
import logging
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import List, Optional

from src.services.database import (
    get_paper_by_id, get_chat_session_user_id,
    save_chat_message, get_chat_history, get_chat_sessions,
    create_chat_session, delete_chat_session, toggle_session_favorite,
    rename_session, check_quota, increment_usage, get_quota_limit,
)
from src.services.database import prune_chat_history
from src.config import CHAT_MAX_ROUNDS_PER_SESSION
from src.services.llm_client import chat_completion_stream
from src.agents.chat_service import build_chat_messages
from src.services.data_flow_monitor import data_flow_monitor as dfm
from backend.deps import require_auth
from backend.i18n import api_error, get_lang

logger = logging.getLogger(__name__)
router = APIRouter()


def _require_session_owner(request: Request, user_id: str, session_id: str, allow_missing: bool = False) -> None:
    """校验会话归属；allow_missing=True 时允许会话不存在（用于自动创建）"""
    owner_id = get_chat_session_user_id(session_id)
    if owner_id is None:
        if allow_missing:
            return
        raise api_error(request, 404, "会话不存在", "Session not found")
    if owner_id != user_id:
        raise api_error(request, 403, "无权访问此会话", "No permission to access this session")


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    paper_ids: List[str] = Field(default_factory=list)
    message: str = Field(..., min_length=1, max_length=10000)


class ChatSessionResponse(BaseModel):
    session_id: str
    is_favorite: Optional[bool] = None


class RenameSessionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)


@router.get("/sessions")
async def list_sessions(request: Request):
    user = await require_auth(request)
    sessions = get_chat_sessions(user["id"])
    return {"sessions": sessions}


@router.get("/sessions/{session_id}")
async def get_session_history(request: Request, session_id: str):
    user = await require_auth(request)
    _require_session_owner(request, user["id"], session_id)
    messages = get_chat_history(session_id)
    for msg in messages:
        msg["ai_generated"] = msg.get("role") == "assistant"
    return {"session_id": session_id, "messages": messages}


@router.post("/sessions/new")
async def create_session(request: Request):
    user = await require_auth(request)
    session_id = str(uuid.uuid4())
    create_chat_session(session_id, user["id"])
    dfm.record("chat", "create_session", user_id=user["id"], detail=session_id)
    return {"session_id": session_id}


@router.patch("/sessions/{session_id}/favorite")
async def toggle_favorite(request: Request, session_id: str):
    user = await require_auth(request)
    _require_session_owner(request, user["id"], session_id)
    new_state = toggle_session_favorite(session_id)
    dfm.record("chat", "favorite", user_id=user["id"], detail=session_id)
    return ChatSessionResponse(session_id=session_id, is_favorite=new_state)


@router.patch("/sessions/{session_id}/rename")
async def rename(request: Request, session_id: str, req: RenameSessionRequest):
    user = await require_auth(request)
    _require_session_owner(request, user["id"], session_id)
    success = rename_session(session_id, req.title)
    if not success:
        raise api_error(request, 404, "会话不存在", "Session not found")
    dfm.record("chat", "rename", user_id=user["id"], detail=session_id)
    return {"success": True, "session_id": session_id, "title": req.title}


@router.delete("/sessions/{session_id}")
async def remove_session(request: Request, session_id: str):
    user = await require_auth(request)
    _require_session_owner(request, user["id"], session_id)
    success = delete_chat_session(session_id)
    if not success:
        raise api_error(request, 404, "会话不存在", "Session not found")
    dfm.record("chat", "delete_session", user_id=user["id"], detail=session_id)
    return {"success": True, "session_id": session_id}


@router.post("/send")
async def send_message(request: Request, req: ChatRequest):
    user = await require_auth(request)
    user_id = user["id"]
    lang = get_lang(request)

    # 检查对话配额
    allowed, current, limit = check_quota(user_id, "chat_messages_per_day")
    if not allowed:
        raise api_error(
            request,
            status_code=429,
            zh=f"今日对话次数已达上限 ({current}/{limit})，升级 Pro 版解锁更多额度",
            en=f"Chat quota reached today ({current}/{limit}). Upgrade to Pro for more.",
        )

    session_id = req.session_id
    paper_ids = req.paper_ids
    user_message = req.message

    # 数据隔离：校验会话归属（会话不存在时允许自动创建，但他人会话禁止访问）
    _require_session_owner(request, user_id, session_id, allow_missing=True)

    # 去重并校验关联论文数量上限
    paper_ids = list(dict.fromkeys(paper_ids))
    max_papers = get_quota_limit(user_id, "papers_per_chat")
    if len(paper_ids) > max_papers:
        raise api_error(
            request,
            status_code=400,
            zh=f"一次对话最多关联 {max_papers} 篇论文，升级 Pro 版解锁更多",
            en=f"Up to {max_papers} papers per chat. Upgrade to Pro for more.",
        )

    # 数据隔离：校验关联论文归属，用户只能使用自己的论文
    for pid in paper_ids:
        paper = get_paper_by_id(pid)
        if not paper or paper.get("user_id") != user_id:
            raise api_error(
                request,
                status_code=403,
                zh=f"无权访问论文 {pid[:8]}",
                en=f"No permission to access paper {pid[:8]}",
            )

    save_chat_message(session_id, "user", user_message)
    history = get_chat_history(session_id)[:-1]

    try:
        messages = build_chat_messages(
            paper_ids=paper_ids, user_message=user_message, chat_history=history, lang=lang,
            user_id=user_id,
        )
    except Exception as e:
        logger.error(f"构建消息失败: {e}")
        error_detail = "消息构建失败，请检查论文是否已抽取" if lang == "zh" else "Failed to build messages, please check if the paper has been extracted"
        save_chat_message(session_id, "assistant", error_detail)

        def error_stream():
            yield "data: " + json.dumps({"type": "error", "content": error_detail}) + "\n\n"
            yield "data: " + json.dumps({"type": "done"}) + "\n\n"

        return StreamingResponse(error_stream(), media_type="text/event-stream")

    def generate():
        full_response = ""
        try:
            for chunk in chat_completion_stream(messages, flow="chat"):
                full_response += chunk
                yield "data: " + json.dumps({"type": "chunk", "content": chunk}) + "\n\n"
        except Exception as e:
            logger.error(f"LLM 流式响应失败: {e}")
            error_msg = "生成回复失败，请稍后重试" if lang == "zh" else "Failed to generate reply, please try again later"
            yield "data: " + json.dumps({"type": "error", "content": error_msg}) + "\n\n"
            full_response = error_msg
            dfm.record("chat", "send", user_id=user_id, status="error", detail=session_id)

        message_id = save_chat_message(session_id, "assistant", full_response)
        pruned = prune_chat_history(session_id, CHAT_MAX_ROUNDS_PER_SESSION * 2)
        increment_usage(user_id, "chat_messages_per_day")
        dfm.record("chat", "send", user_id=user_id, detail=session_id, meta={"papers": paper_ids})
        if pruned > 0:
            rounds = pruned // 2
            notice = (
                f"对话轮数已达上限（{CHAT_MAX_ROUNDS_PER_SESSION} 轮），最早的 {rounds} 轮对话已被自动删除"
                if lang == "zh"
                else f"Conversation reached the {CHAT_MAX_ROUNDS_PER_SESSION}-round limit; the earliest {rounds} round(s) were auto-removed"
            )
            yield "data: " + json.dumps({"type": "notice", "content": notice, "deleted": pruned}) + "\n\n"
        yield "data: " + json.dumps({"type": "done", "message_id": message_id, "ai_generated": True}) + "\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")
