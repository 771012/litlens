# -*- coding: utf-8 -*-
"""ColaKey 自动刷新管理器

通过 LuckyCola getColaKey API 自动获取和刷新 ColaKey。
ColaKey 有过期时间，本模块在每次获取时检查是否即将过期，
若过期或即将过期则自动刷新。

API 文档: https://luckycola.com.cn/public/docs/shares/api/getColaKey.html
  - POST https://luckycola.com.cn/ai/getColaKey
  - 参数: appKey, uid
  - 返回: { code: 0, msg, data: { cola_key, end_time (ms), end_time_str } }
"""

import json
import logging
import os
import time
import urllib.parse
import urllib.request
import threading
from datetime import datetime
from typing import Optional

from src.services.data_flow_monitor import data_flow_monitor

logger = logging.getLogger(__name__)

# 刷新提前量：在过期前 5 分钟就触发刷新
REFRESH_BUFFER_SECONDS = 300

# API 端点
GET_COLA_KEY_URL = "https://luckycola.com.cn/ai/getColaKey"

# 业务成功码：LuckyCola 接口以 code=0 表示成功（兼容部分返回 200 的接口）
SUCCESS_CODES = (0, 200)

# 连续刷新失败告警阈值：连续失败达到该次数时触发一次告警事件
FAILURE_ALERT_THRESHOLD = int(os.getenv("COLA_KEY_ALERT_THRESHOLD", "3"))


class ColaKeyManager:
    """ColaKey 自动刷新管理器（线程安全的单例模式）"""

    def __init__(self, app_key: str = "", uid: str = ""):
        self._app_key = app_key
        self._uid = uid
        self._cola_key: Optional[str] = None
        self._end_time: float = 0.0  # 过期时间戳（秒）
        self._end_time_str: str = ""
        self._lock = threading.Lock()
        self._initialized = False
        # 健康度指标：连续失败用于告警，累计值用于状态展示
        self._consecutive_failures = 0
        self._total_successes = 0
        self._total_failures = 0
        self._last_error = ""
        self._last_error_at = 0.0
        self._last_success_at = 0.0
        self._alerting = False

    @property
    def configured(self) -> bool:
        """检查是否配置了 appKey 和 uid"""
        return bool(self._app_key and self._uid)

    def get_valid_key(self) -> Optional[str]:
        """获取有效的 ColaKey，过期或即将过期时自动刷新。

        Returns:
            有效的 ColaKey 字符串，刷新失败返回 None
        """
        with self._lock:
            if self._is_key_valid():
                return self._cola_key

            # Key 不存在或已过期/即将过期，尝试刷新
            if self._refresh():
                return self._cola_key

            # 刷新失败，如果旧 key 还没真正过期则降级使用
            if self._cola_key and time.time() < self._end_time:
                logger.warning("ColaKey 刷新失败，降级使用尚未过期的缓存 key")
                return self._cola_key

            logger.error("ColaKey 刷新失败且无可用缓存 key")
            return None

    def _is_key_valid(self) -> bool:
        """检查当前缓存的 key 是否有效（未过期且在 buffer 范围内）"""
        if not self._cola_key:
            return False
        remaining = self._end_time - time.time()
        return remaining > REFRESH_BUFFER_SECONDS

    def _on_failure(self, detail: str) -> None:
        """刷新失败统一处理：累计失败次数，达到阈值时触发一次告警。

        仅在跨越阈值的那一次触发告警，避免持续失败时反复告警刷屏；
        恢复成功后由 _on_success 解除告警状态。
        """
        self._consecutive_failures += 1
        self._total_failures += 1
        self._last_error = detail
        self._last_error_at = time.time()

        if self._consecutive_failures >= FAILURE_ALERT_THRESHOLD and not self._alerting:
            self._alerting = True
            logger.error(
                "ColaKey 连续刷新失败 %d 次，邮件验证码可能不可用；最近错误: %s",
                self._consecutive_failures, detail,
            )
            data_flow_monitor.record(
                "email", "cola_key_alert", status="error",
                detail=f"连续失败{self._consecutive_failures}次: {detail}",
            )

    def _on_success(self) -> None:
        """刷新成功统一处理：清零失败计数，若处于告警状态则记录恢复事件。"""
        self._consecutive_failures = 0
        self._total_successes += 1
        self._last_error = ""
        self._last_success_at = time.time()

        if self._alerting:
            self._alerting = False
            logger.info("ColaKey 刷新已恢复正常，告警解除")
            data_flow_monitor.record("email", "cola_key_recovered", detail="刷新已恢复正常")

    def _refresh(self) -> bool:
        """调用 getColaKey API 刷新 ColaKey。

        Returns:
            True 刷新成功，False 失败
        """
        if not self.configured:
            logger.warning("ColaKey 管理器未配置 appKey/uid，跳过自动刷新")
            data_flow_monitor.record("email", "cola_key_refresh", status="error", detail="not configured")
            return False

        try:
            params = {
                "appKey": self._app_key,
                "uid": self._uid,
            }
            payload = json.dumps(params).encode("utf-8")
            req = urllib.request.Request(
                GET_COLA_KEY_URL,
                data=payload,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                },
            )

            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", errors="replace")

            result = json.loads(body)

            if result.get("code") not in SUCCESS_CODES:
                detail = f"code={result.get('code')} msg={result.get('msg', '')}"
                logger.error("ColaKey API 返回错误: %s", detail)
                data_flow_monitor.record("email", "cola_key_refresh", status="error", detail=detail)
                self._on_failure(detail)
                return False

            data = result.get("data", {})
            new_key = data.get("cola_key", "")
            end_time_ms = data.get("end_time", 0)
            end_time_str = data.get("end_time_str", "")

            if not new_key:
                logger.error("ColaKey API 返回空 cola_key")
                data_flow_monitor.record("email", "cola_key_refresh", status="error", detail="empty cola_key")
                self._on_failure("empty cola_key")
                return False

            self._cola_key = new_key
            self._end_time = end_time_ms / 1000.0  # 毫秒转秒
            self._end_time_str = end_time_str
            self._initialized = True

            logger.info("ColaKey 刷新成功，有效期至 %s", self._end_time_str)
            data_flow_monitor.record("email", "cola_key_refresh", detail="ok")
            self._on_success()
            return True

        except urllib.error.URLError as exc:
            logger.error("ColaKey API 网络请求失败: %s", exc)
            data_flow_monitor.record("email", "cola_key_refresh", status="error", detail=f"URLError: {exc}")
            self._on_failure(f"URLError: {exc}")
            return False
        except (json.JSONDecodeError, ValueError) as exc:
            logger.error("ColaKey API 响应解析失败: %s", exc)
            data_flow_monitor.record("email", "cola_key_refresh", status="error", detail=f"parse: {exc}")
            self._on_failure(f"parse: {exc}")
            return False
        except Exception as exc:
            logger.error("ColaKey 刷新未知错误: %s", exc)
            data_flow_monitor.record("email", "cola_key_refresh", status="error", detail=str(exc))
            self._on_failure(str(exc))
            return False

    def get_status(self) -> dict:
        """获取当前 ColaKey 状态信息"""
        now = time.time()
        remaining = max(0, self._end_time - now)
        return {
            "configured": self.configured,
            "has_key": bool(self._cola_key),
            "end_time_str": self._end_time_str,
            "remaining_seconds": round(remaining, 1),
            "remaining_human": _format_duration(remaining),
            "is_valid": self._is_key_valid(),
            # 健康度：未配置视为 unknown，连续失败达阈值视为 unhealthy
            "healthy": self._health_state(),
            "alerting": self._alerting,
            "consecutive_failures": self._consecutive_failures,
            "total_successes": self._total_successes,
            "total_failures": self._total_failures,
            "last_error": self._last_error,
            "last_error_at": _format_ts(self._last_error_at),
            "last_success_at": _format_ts(self._last_success_at),
        }

    def _health_state(self) -> str:
        """健康状态：unhealthy / degraded / healthy / unknown"""
        if not self.configured:
            return "unknown"
        if self._alerting:
            return "unhealthy"
        if self._consecutive_failures > 0:
            return "degraded"
        if self._cola_key:
            return "healthy"
        return "unknown"


def _format_ts(ts: float) -> str:
    """时间戳转本地可读字符串，0 表示从未发生"""
    if not ts:
        return ""
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _format_duration(seconds: float) -> str:
    """将秒数格式化为人类可读字符串"""
    if seconds <= 0:
        return "已过期"
    if seconds < 60:
        return f"{int(seconds)}秒"
    if seconds < 3600:
        return f"{int(seconds // 60)}分{int(seconds % 60)}秒"
    hours = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    if hours < 24:
        return f"{hours}小时{mins}分"
    days = hours // 24
    hours = hours % 24
    return f"{days}天{hours}小时"


# 全局单例 - 从环境变量读取配置
_manager: Optional[ColaKeyManager] = None


def get_manager() -> ColaKeyManager:
    """获取全局 ColaKey 管理器单例"""
    global _manager
    if _manager is None:
        _manager = ColaKeyManager(
            app_key=os.getenv("COLA_APP_KEY", ""),
            uid=os.getenv("COLA_UID", ""),
        )
    return _manager


def get_cola_key() -> Optional[str]:
    """便捷函数：获取有效的 ColaKey"""
    return get_manager().get_valid_key()


def get_status() -> dict:
    """便捷函数：获取 ColaKey 状态"""
    return get_manager().get_status()
