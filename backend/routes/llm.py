# -*- coding: utf-8 -*-
"""用户自带 LLM 配置（BYOK）的连通性测试。

设计要点：
- 配置来自请求头（见 ``src/services/llm_override.py``），只存在于**本次请求
  上下文**里：不落库、不写日志、请求结束即丢弃。
- 这是一次极小的调用（``max_tokens=8``），消耗的是**用户自己的**额度。
"""
import logging

from fastapi import APIRouter, Request

from backend.i18n import api_error
from backend.rates import limiter
from src.services.llm_client import chat_completion
from src.services.llm_override import get_current_override

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/test")
@limiter.limit("10/minute")
async def test_connection(request: Request):
    """用当前请求头里的配置发一次最小请求，验证 key / base_url / model 是否可用。"""
    override = get_current_override()
    if override is None:
        raise api_error(
            request, 400,
            "请先填写你自己的 API 配置（base_url + api_key）",
            "Please fill in your own API configuration (base_url + api_key) first",
        )

    try:
        reply = chat_completion(
            [{"role": "user", "content": "ping"}],
            max_tokens=8,
            override=override,
        )
    except Exception as exc:  # noqa: BLE001 - 供应商错误原样反馈给用户
        logger.warning("BYOK 连通性测试失败: %s", exc)
        raise api_error(
            request, 502,
            f"连接失败：{exc}",
            f"Connection failed: {exc}",
        )

    return {
        "ok": True,
        "model": override.model or "",
        "reply": (reply or "").strip()[:60],
    }
