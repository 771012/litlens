# -*- coding: utf-8 -*-
"""FastAPI 依赖注入 - 认证 + 配额检查"""
import logging
from fastapi import Request

from backend.routes.auth import get_current_user
from backend.i18n import api_error
from src import config
from src.services import database as db

logger = logging.getLogger(__name__)


async def require_auth(request: Request) -> dict:
    """要求用户已登录，返回用户信息。

    单机模式的放行逻辑集中在 :func:`backend.routes.auth.get_current_user`，
    这里保持单一入口，避免两处判断不一致。
    """
    return await get_current_user(request)


async def require_quota(request: Request, action: str) -> dict:
    """要求用户已登录且在配额内（单机模式无配额概念）。"""
    if config.SINGLE_USER_MODE:
        return await require_auth(request)
    user = await get_current_user(request)
    allowed, current, limit = db.check_quota(user["id"], action)
    if not allowed:
        raise api_error(
            request,
            status_code=429,
            zh=f"今日{action}用量已达上限 ({current}/{limit})，升级 Pro 版解锁更多额度",
            en=f"{action} usage limit reached today ({current}/{limit}). Upgrade to Pro for more.",
        )
    return user
