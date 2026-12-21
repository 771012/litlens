# -*- coding: utf-8 -*-
"""FastAPI 后端入口"""
import sys
import os
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from backend.config import settings
from backend.rates import limiter
from backend.i18n import get_lang
from backend.public_pages import resolve_dist_file
from backend.routes import library, extraction, comparison, chat, auth, admin, feedback, content_feedback, payment, eval as eval_routes, metrics, llm as llm_routes
from backend.middleware.performance import PerformanceMiddleware
from src.services.llm_override import LLMOverrideError, parse_override, use_override
from src.services.database import init_db
from src.services.data_flow_monitor import data_flow_monitor
from src import config as app_config
from src.services import payment as payment_svc
from src.utils.logging_config import setup_logging

# 集中日志配置
log_level = os.getenv("LOG_LEVEL", "INFO")
log_file = str(ROOT_DIR / "data" / "logs" / "app.log")
setup_logging(log_level=log_level, log_file=log_file)
logger = logging.getLogger(__name__)

# 初始化数据库
init_db()


async def data_flow_prune_loop() -> None:
    """后台任务：周期性清理超出保留期的数据流监控事件"""
    interval_hours = int(os.getenv("DATA_FLOW_PRUNE_INTERVAL_HOURS", "24"))
    interval_seconds = max(1, interval_hours) * 3600
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            pruned = await asyncio.to_thread(data_flow_monitor.prune)
            if pruned:
                logger.info("已清理 %d 条过期数据流监控事件", pruned)
        except asyncio.CancelledError:
            break
        except Exception:  # noqa: BLE001
            logger.exception("数据流监控清理任务异常")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动后台任务：支付订单清理 + 数据流监控事件清理"""
    # 单机模式：自举固定本地用户（幂等），让开源自托管版打开即用
    if app_config.SINGLE_USER_MODE:
        try:
            from src.services import database as _db

            local_user = _db.ensure_local_user()
            logger.info(
                "单机模式已启用：本地用户 %s 就绪（无登录 / 无配额 / 无支付）",
                (local_user or {}).get("id"),
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("单机模式本地用户初始化失败: %s", exc)
    try:
        # 启动时清理超出保留期的数据流监控事件（幂等）
        pruned = data_flow_monitor.prune()
        if pruned:
            logger.info("已清理 %d 条过期数据流监控事件", pruned)
    except Exception as exc:  # noqa: BLE001
        logger.warning("数据流监控事件清理失败: %s", exc)
    # 回调验签公钥缺失会让支付/退款回调全部失败（只能靠主动查单兜底），启动时先提醒
    if not app_config.WECHAT_PAY_MOCK and not payment_svc.has_callback_verify_key():
        logger.warning(
            "微信支付回调验签公钥缺失：支付/退款回调将无法处理（只能靠主动查单兜底）。"
            "请配置 WECHAT_PAY_PUBLIC_KEY_PATH，或把微信支付公钥 PEM 放入 data/certs"
        )
    cleanup_task = asyncio.create_task(payment.payment_cleanup_loop())
    prune_task = asyncio.create_task(data_flow_prune_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        prune_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
        try:
            await prune_task
        except asyncio.CancelledError:
            pass
        # 优雅关闭：刷出监控队列中待落库的事件
        await asyncio.to_thread(data_flow_monitor.close)


app = FastAPI(
    title="LitLens",
    description="论文精读与横向对比：多领域系统模板，自带 API Key，本地部署，数据不出你的机器",
    version="1.0.0",
    lifespan=lifespan,
)

# 注册限流器
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Performance monitoring middleware
app.add_middleware(PerformanceMiddleware)

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Requested-With",
        # BYOK：用户自带的 LLM 配置（见 src/services/llm_override.py）
        "X-LLM-Key",
        "X-LLM-Base-URL",
        "X-LLM-Model",
        "X-LLM-Embedding-Model",
    ],
    expose_headers=["Content-Length"],
    max_age=600,
)


@app.middleware("http")
async def byok_llm_override(request: Request, call_next):
    """把请求头里的用户自带 LLM 配置注入本次请求上下文（BYOK）。

    只在本次请求内生效：不落库、不写日志、请求结束自动还原。
    校验失败直接 400，避免带着非法配置去连接外部地址（SSRF 防线）。
    """
    try:
        override = parse_override(
            request.headers.get("x-llm-key"),
            request.headers.get("x-llm-base-url"),
            request.headers.get("x-llm-model"),
            request.headers.get("x-llm-embedding-model"),
        )
    except LLMOverrideError as exc:
        lang = get_lang(request)
        detail = (
            f"LLM 配置无效：{exc}" if lang == "zh"
            else f"Invalid LLM configuration: {exc}"
        )
        return JSONResponse(status_code=400, content={"detail": detail})

    with use_override(override):
        return await call_next(request)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"未处理异常 [{request.method} {request.url}]: {exc}", exc_info=True)
    lang = get_lang(request)
    detail = "服务器内部错误，请稍后重试" if lang == "zh" else "Internal server error, please try again later"
    return JSONResponse(
        status_code=500,
        content={"detail": detail},
    )


# 前端启动配置（无需鉴权）
@app.get("/api/config")
async def get_app_config():
    """返回前端启动时需要知道的运行形态。

    no-store：这个响应决定前端走单机还是 SaaS 分支，绝不能被浏览器
    启发式缓存——否则换部署形态后浏览器还会拿旧值，把用户弹去 /login。
    """
    return JSONResponse(
        {
            "single_user": app_config.SINGLE_USER_MODE,
            "payment_enabled": app_config.PAYMENT_ENABLED,
            "version": app.version,
        },
        headers={"Cache-Control": "no-store"},
    )


def _dist_file_response(target, status_code: int):
    """托管 dist 静态文件；HTML 一律 no-cache（带 etag 协商缓存）。

    index.html / landing.html / 404.html 没有 Cache-Control 时，浏览器会按
    「最后修改时间」启发式缓存，发版后用户可能长时间拿不到新前端。
    带 hash 的 assets 不受影响，仍可长期缓存。
    """
    headers = {"Cache-Control": "no-cache"} if str(target).lower().endswith(".html") else None
    return FileResponse(target, status_code=status_code, headers=headers)


# 注册路由
app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(library.router, prefix="/api/library", tags=["文献库"])
app.include_router(extraction.router, prefix="/api/extraction", tags=["结构化抽取"])
app.include_router(comparison.router, prefix="/api/comparison", tags=["多篇对比"])
app.include_router(chat.router, prefix="/api/chat", tags=["Agent对话"])
app.include_router(admin.router, prefix="/api/admin", tags=["管理后台"])
app.include_router(feedback.router, prefix="/api/feedback", tags=["用户反馈"])
app.include_router(content_feedback.router, prefix="/api/content-feedback", tags=["内容反馈"])
app.include_router(payment.router, prefix="/api/payment", tags=["支付"])
app.include_router(eval_routes.router, prefix="/api/eval", tags=["AI评测"])
app.include_router(metrics.router, prefix="/api/metrics", tags=["性能指标"])
app.include_router(llm_routes.router, prefix="/api/llm", tags=["LLM 配置"])


@app.get("/", include_in_schema=False)
async def root():
    target, status_code = resolve_dist_file(FRONTEND_DIST, "", single_user=app_config.SINGLE_USER_MODE)
    if target is not None:
        return _dist_file_response(target, status_code)
    return {"message": "AI文献对比Agent API", "version": "1.0.0"}


@app.get("/api/health")
async def health_check():
    checks = {"status": "ok", "checks": {}}
    try:
        from src.services.database import get_connection
        with get_connection() as conn:
            conn.execute("SELECT 1")
        checks["checks"]["database"] = "ok"
    except Exception as e:
        logger.error(f"数据库检查失败: {e}")
        checks["checks"]["database"] = "error"
        checks["status"] = "degraded"

    from src.config import LLM_API_KEY
    if LLM_API_KEY and not LLM_API_KEY.startswith("sk-your-"):
        checks["checks"]["llm_api"] = "configured"
    else:
        checks["checks"]["llm_api"] = "not_configured"
        checks["status"] = "degraded"

    from src.config import DATA_DIR
    if DATA_DIR.exists() and os.access(str(DATA_DIR), os.W_OK):
        checks["checks"]["data_dir"] = "ok"
    else:
        checks["checks"]["data_dir"] = "error"
        checks["status"] = "degraded"

    # ColaKey 健康度：未配置不算故障（开发模式），连续刷新失败告警才算降级
    from src.services.cola_key_manager import get_status as get_cola_key_status
    cola_key = get_cola_key_status()
    if not cola_key.get("configured"):
        checks["checks"]["cola_key"] = "not_configured"
    elif cola_key.get("alerting"):
        checks["checks"]["cola_key"] = "error"
        checks["status"] = "degraded"
    else:
        checks["checks"]["cola_key"] = "ok"

    return checks

# === 单端口部署：托管 Vue 前端构建产物 (SPA) ===
# 前端构建到 frontend/dist 后，由同一个 8000 端口直接提供页面与接口。
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        # API 路径未匹配到路由时返回 JSON 404，避免前端拿到 HTML
        if full_path.split("/", 1)[0] == "api":
            return JSONResponse(status_code=404, content={"detail": "Not Found"})

        # 公开页文件、目录索引与 SPA 壳由纯函数统一决定，未知路径返回真 404
        target, status_code = resolve_dist_file(
            FRONTEND_DIST, full_path, single_user=app_config.SINGLE_USER_MODE
        )
        if target is None:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        return _dist_file_response(target, status_code)
