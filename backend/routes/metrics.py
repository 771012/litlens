# -*- coding: utf-8 -*-
"""性能指标 API 路由"""
import logging
from fastapi import APIRouter, Request
from backend.deps import require_auth
from src.services.performance_monitor import monitor
from src.services.cola_key_manager import get_status as get_cola_key_status

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/metrics")
async def get_metrics(request: Request):
    """获取性能指标（需要管理员权限）"""
    from backend.routes.admin import require_admin
    await require_admin(request)
    summary = monitor.get_summary()
    summary["cola_key"] = get_cola_key_status()
    return summary


@router.get("/health-enhanced")
async def health_enhanced(request: Request):
    """增强版健康检查（包含性能摘要，无需认证）"""
    from backend.main import health_check
    base_health = await health_check()
    
    # 添加性能摘要
    summary = monitor.get_summary()
    base_health["performance"] = {
        "uptime": summary["uptime_human"],
        "total_requests": summary["total_requests"],
        "error_rate": f"{summary['error_rate']}%",
        "avg_response_time_ms": summary["avg_response_time"],
        "llm_calls": summary["llm"]["call_count"],
        "llm_errors": summary["llm"]["errors"],
    }
    
    return base_health


@router.post("/metrics/reset")
async def reset_metrics(request: Request):
    """重置性能指标（需要管理员权限）"""
    from backend.routes.admin import require_admin
    await require_admin(request)
    monitor.reset()
    return {"message": "Metrics reset successfully"}
