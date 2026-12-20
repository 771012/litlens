# -*- coding: utf-8 -*-
"""性能监测中间件和指标收集"""
import time
import logging
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import threading

logger = logging.getLogger(__name__)


@dataclass
class RequestMetrics:
    """请求指标"""
    count: int = 0
    total_time: float = 0.0
    min_time: float = float('inf')
    max_time: float = 0.0
    errors: int = 0
    last_access: Optional[datetime] = None

    @property
    def avg_time(self) -> float:
        return self.total_time / self.count if self.count > 0 else 0.0

    def record(self, duration: float, is_error: bool = False):
        self.count += 1
        self.total_time += duration
        self.min_time = min(self.min_time, duration)
        self.max_time = max(self.max_time, duration)
        if is_error:
            self.errors += 1
        self.last_access = datetime.now()


@dataclass
class LLMCallMetrics:
    """LLM 调用指标"""
    call_count: int = 0
    total_tokens: int = 0
    total_time: float = 0.0
    total_cost: float = 0.0
    errors: int = 0
    by_model: Dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def record(self, model: str, duration: float, tokens: int = 0, cost: float = 0.0, is_error: bool = False):
        self.call_count += 1
        self.total_time += duration
        self.total_tokens += tokens
        self.total_cost += cost
        self.by_model[model] += 1
        if is_error:
            self.errors += 1


class PerformanceMonitor:
    """性能监测器"""

    def __init__(self):
        self.endpoint_metrics: Dict[str, RequestMetrics] = defaultdict(RequestMetrics)
        self.llm_metrics = LLMCallMetrics()
        self.db_metrics = RequestMetrics()
        self.vector_metrics = RequestMetrics()
        self.start_time = datetime.now()
        self._lock = threading.Lock()

    def record_request(self, endpoint: str, duration: float, status_code: int):
        """记录请求指标"""
        with self._lock:
            is_error = status_code >= 400
            self.endpoint_metrics[endpoint].record(duration, is_error)

    def record_llm_call(self, model: str, duration: float, tokens: int = 0, cost: float = 0.0, is_error: bool = False):
        """记录 LLM 调用"""
        with self._lock:
            self.llm_metrics.record(model, duration, tokens, cost, is_error)

    def record_db_operation(self, duration: float, is_error: bool = False):
        """记录数据库操作"""
        with self._lock:
            self.db_metrics.record(duration, is_error)

    def record_vector_operation(self, duration: float, is_error: bool = False):
        """记录向量库操作"""
        with self._lock:
            self.vector_metrics.record(duration, is_error)

    def get_summary(self) -> dict:
        """获取性能摘要"""
        uptime = (datetime.now() - self.start_time).total_seconds()

        # 按请求量排序的端点
        top_endpoints = sorted(
            self.endpoint_metrics.items(),
            key=lambda x: x[1].count,
            reverse=True
        )[:10]

        return {
            "uptime_seconds": round(uptime, 2),
            "uptime_human": self._format_uptime(uptime),
            "total_requests": sum(m.count for m in self.endpoint_metrics.values()),
            "total_errors": sum(m.errors for m in self.endpoint_metrics.values()),
            "error_rate": self._calc_error_rate(),
            "avg_response_time": self._calc_avg_response_time(),
            "endpoints": {
                path: {
                    "count": m.count,
                    "avg_time_ms": round(m.avg_time * 1000, 2),
                    "min_time_ms": round(m.min_time * 1000, 2) if m.min_time != float('inf') else 0,
                    "max_time_ms": round(m.max_time * 1000, 2),
                    "errors": m.errors,
                    "last_access": m.last_access.isoformat() if m.last_access else None,
                }
                for path, m in top_endpoints
            },
            "llm": {
                "call_count": self.llm_metrics.call_count,
                "total_tokens": self.llm_metrics.total_tokens,
                "total_time_seconds": round(self.llm_metrics.total_time, 2),
                "avg_time_ms": round(self.llm_metrics.total_time / self.llm_metrics.call_count * 1000, 2) if self.llm_metrics.call_count > 0 else 0,
                "total_cost": round(self.llm_metrics.total_cost, 4),
                "errors": self.llm_metrics.errors,
                "by_model": dict(self.llm_metrics.by_model),
            },
            "database": {
                "operation_count": self.db_metrics.count,
                "avg_time_ms": round(self.db_metrics.avg_time * 1000, 2),
                "errors": self.db_metrics.errors,
            },
            "vector_store": {
                "operation_count": self.vector_metrics.count,
                "avg_time_ms": round(self.vector_metrics.avg_time * 1000, 2),
                "errors": self.vector_metrics.errors,
            },
        }

    def _calc_error_rate(self) -> float:
        total = sum(m.count for m in self.endpoint_metrics.values())
        errors = sum(m.errors for m in self.endpoint_metrics.values())
        return round(errors / total * 100, 2) if total > 0 else 0.0

    def _calc_avg_response_time(self) -> float:
        total_time = sum(m.total_time for m in self.endpoint_metrics.values())
        total_count = sum(m.count for m in self.endpoint_metrics.values())
        return round(total_time / total_count * 1000, 2) if total_count > 0 else 0.0

    def _format_uptime(self, seconds: float) -> str:
        days = int(seconds // 86400)
        hours = int((seconds % 86400) // 3600)
        minutes = int((seconds % 3600) // 60)
        if days > 0:
            return f"{days}d {hours}h {minutes}m"
        elif hours > 0:
            return f"{hours}h {minutes}m"
        else:
            return f"{minutes}m"

    def reset(self):
        """重置所有指标"""
        with self._lock:
            self.endpoint_metrics.clear()
            self.llm_metrics = LLMCallMetrics()
            self.db_metrics = RequestMetrics()
            self.vector_metrics = RequestMetrics()
            self.start_time = datetime.now()


# 全局实例
monitor = PerformanceMonitor()
