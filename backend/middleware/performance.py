# -*- coding: utf-8 -*-
"""性能监测中间件"""
import time
import logging
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from src.services.performance_monitor import monitor

logger = logging.getLogger(__name__)


class PerformanceMiddleware(BaseHTTPMiddleware):
    """性能监测中间件 - 自动记录所有请求的耗时"""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()

        # 记录请求开始
        endpoint = request.url.path
        method = request.method

        try:
            response = await call_next(request)
            duration = time.time() - start_time

            # 记录指标
            monitor.record_request(
                endpoint=f"{method} {endpoint}",
                duration=duration,
                status_code=response.status_code
            )

            # 添加响应时间头
            response.headers["X-Response-Time"] = f"{duration * 1000:.2f}ms"

            # 慢请求告警（超过 3 秒）
            if duration > 3.0:
                logger.warning(
                    f"Slow request: {method} {endpoint} took {duration:.2f}s "
                    f"(status={response.status_code})"
                )

            return response

        except Exception as e:
            duration = time.time() - start_time
            monitor.record_request(
                endpoint=f"{method} {endpoint}",
                duration=duration,
                status_code=500
            )
            logger.error(f"Request failed: {method} {endpoint} - {e}")
            raise
