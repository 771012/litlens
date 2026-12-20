# -*- coding: utf-8 -*-
"""ColaKey 管理器测试"""
import os
import time
import json
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


class TestColaKeyManager:
    def setup_method(self):
        # Reset the global manager for each test
        import src.services.cola_key_manager as mod
        mod._manager = None

    def test_manager_not_configured(self):
        from src.services.cola_key_manager import ColaKeyManager
        mgr = ColaKeyManager(app_key="", uid="")
        assert not mgr.configured
        assert mgr.get_valid_key() is None

    def test_manager_configured(self):
        from src.services.cola_key_manager import ColaKeyManager
        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        assert mgr.configured

    def test_api_endpoint_points_to_api_not_docs_page(self):
        """回归：接口地址曾误写成文档页路径，导致 404"""
        from src.services.cola_key_manager import GET_COLA_KEY_URL
        assert GET_COLA_KEY_URL == "https://luckycola.com.cn/ai/getColaKey"
        assert "/public/docs/" not in GET_COLA_KEY_URL

    @patch("urllib.request.urlopen")
    def test_refresh_success_with_code_zero(self, mock_urlopen):
        """LuckyCola 接口以 code=0 表示成功，不应被当作失败"""
        from src.services.cola_key_manager import ColaKeyManager
        future_end_time = int((time.time() + 3600) * 1000)
        response_data = json.dumps({
            "code": 0,
            "msg": "colaKey获取成功",
            "data": {
                "cola_key": "zero_code_key",
                "end_time": future_end_time,
                "end_time_str": "2026-08-15 23:59:59"
            }
        }).encode("utf-8")

        mock_resp = MagicMock()
        mock_resp.read.return_value = response_data
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_resp

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        assert mgr.get_valid_key() == "zero_code_key"

    def test_health_state_progression(self):
        """健康状态：未配置 unknown → 失败 degraded → 达阈值 unhealthy"""
        from src.services.cola_key_manager import ColaKeyManager, FAILURE_ALERT_THRESHOLD
        unconfigured = ColaKeyManager(app_key="", uid="")
        assert unconfigured.get_status()["healthy"] == "unknown"

        mgr = ColaKeyManager(app_key="k", uid="u")
        assert mgr.get_status()["healthy"] == "unknown"
        mgr._on_failure("boom")
        assert mgr.get_status()["healthy"] == "degraded"
        for _ in range(FAILURE_ALERT_THRESHOLD - 1):
            mgr._on_failure("boom")
        assert mgr.get_status()["healthy"] == "unhealthy"

    @patch("src.services.cola_key_manager.data_flow_monitor")
    @patch("urllib.request.urlopen")
    def test_consecutive_failures_alert_only_once(self, mock_urlopen, mock_monitor):
        """连续失败达阈值只告警一次，持续失败不重复刷屏"""
        import urllib.error
        from src.services.cola_key_manager import ColaKeyManager, FAILURE_ALERT_THRESHOLD
        mock_urlopen.side_effect = urllib.error.URLError("boom")

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        for _ in range(FAILURE_ALERT_THRESHOLD):
            assert mgr.get_valid_key() is None

        def alert_calls():
            return [c for c in mock_monitor.record.call_args_list if c.args[1] == "cola_key_alert"]

        assert mgr._alerting is True
        assert mgr._consecutive_failures == FAILURE_ALERT_THRESHOLD
        assert mgr.get_status()["healthy"] == "unhealthy"
        assert len(alert_calls()) == 1

        assert mgr.get_valid_key() is None
        assert len(alert_calls()) == 1

    @patch("src.services.cola_key_manager.data_flow_monitor")
    @patch("urllib.request.urlopen")
    def test_recovery_clears_alert(self, mock_urlopen, mock_monitor):
        """刷新恢复成功后告警解除，并记录恢复事件"""
        import urllib.error
        from src.services.cola_key_manager import ColaKeyManager, FAILURE_ALERT_THRESHOLD
        mock_urlopen.side_effect = urllib.error.URLError("boom")

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        for _ in range(FAILURE_ALERT_THRESHOLD):
            mgr.get_valid_key()
        assert mgr._alerting is True

        future_end_time = int((time.time() + 3600) * 1000)
        response_data = json.dumps({
            "code": 0,
            "msg": "colaKey获取成功",
            "data": {
                "cola_key": "recovered_key",
                "end_time": future_end_time,
                "end_time_str": "2026-12-09 16:00:00"
            }
        }).encode("utf-8")
        mock_resp = MagicMock()
        mock_resp.read.return_value = response_data
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.side_effect = None
        mock_urlopen.return_value = mock_resp

        assert mgr.get_valid_key() == "recovered_key"
        assert mgr._alerting is False
        assert mgr._consecutive_failures == 0
        assert mgr.get_status()["healthy"] == "healthy"
        recovered = [c for c in mock_monitor.record.call_args_list if c.args[1] == "cola_key_recovered"]
        assert len(recovered) == 1

    @patch("urllib.request.urlopen")
    def test_refresh_success(self, mock_urlopen):
        from src.services.cola_key_manager import ColaKeyManager
        # Mock API response
        future_end_time = int((time.time() + 3600) * 1000)  # 1 hour from now
        response_data = json.dumps({
            "code": 200,
            "data": {
                "cola_key": "test_cola_key_123",
                "end_time": future_end_time,
                "end_time_str": "2026-08-15 23:59:59"
            }
        }).encode("utf-8")

        mock_resp = MagicMock()
        mock_resp.read.return_value = response_data
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_resp

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        key = mgr.get_valid_key()
        assert key == "test_cola_key_123"

    @patch("urllib.request.urlopen")
    def test_refresh_api_error(self, mock_urlopen):
        from src.services.cola_key_manager import ColaKeyManager
        response_data = json.dumps({
            "code": 500,
            "msg": "Internal Server Error"
        }).encode("utf-8")

        mock_resp = MagicMock()
        mock_resp.read.return_value = response_data
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_resp

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        key = mgr.get_valid_key()
        assert key is None

    @patch("urllib.request.urlopen")
    def test_key_cached_and_reused(self, mock_urlopen):
        from src.services.cola_key_manager import ColaKeyManager
        future_end_time = int((time.time() + 7200) * 1000)  # 2 hours
        response_data = json.dumps({
            "code": 200,
            "data": {
                "cola_key": "cached_key",
                "end_time": future_end_time,
                "end_time_str": "2026-08-16 00:00:00"
            }
        }).encode("utf-8")

        mock_resp = MagicMock()
        mock_resp.read.return_value = response_data
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = mock_resp

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        key1 = mgr.get_valid_key()
        key2 = mgr.get_valid_key()
        assert key1 == key2 == "cached_key"
        # API should only be called once since key is cached
        assert mock_urlopen.call_count == 1

    @patch("urllib.request.urlopen")
    def test_expired_key_triggers_refresh(self, mock_urlopen):
        from src.services.cola_key_manager import ColaKeyManager
        # First call returns an already-expired-ish key (within buffer)
        almost_expired_time = int((time.time() + 60) * 1000)  # 1 min left (< 5 min buffer)
        response1 = json.dumps({
            "code": 200,
            "data": {
                "cola_key": "almost_expired",
                "end_time": almost_expired_time,
                "end_time_str": "2026-08-15 20:01:00"
            }
        }).encode("utf-8")

        fresh_time = int((time.time() + 7200) * 1000)
        response2 = json.dumps({
            "code": 200,
            "data": {
                "cola_key": "fresh_key",
                "end_time": fresh_time,
                "end_time_str": "2026-08-16 00:00:00"
            }
        }).encode("utf-8")

        mock_resp1 = MagicMock()
        mock_resp1.read.return_value = response1
        mock_resp1.__enter__ = MagicMock(return_value=mock_resp1)
        mock_resp1.__exit__ = MagicMock(return_value=False)

        mock_resp2 = MagicMock()
        mock_resp2.read.return_value = response2
        mock_resp2.__enter__ = MagicMock(return_value=mock_resp2)
        mock_resp2.__exit__ = MagicMock(return_value=False)

        mock_urlopen.side_effect = [mock_resp1, mock_resp2]

        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        key1 = mgr.get_valid_key()
        assert key1 == "almost_expired"

        # Second call should trigger refresh (within buffer)
        key2 = mgr.get_valid_key()
        assert key2 == "fresh_key"

    def test_get_status(self):
        from src.services.cola_key_manager import ColaKeyManager
        mgr = ColaKeyManager(app_key="test_key", uid="test_uid")
        status = mgr.get_status()
        assert status["configured"] is True
        assert status["has_key"] is False
        assert status["is_valid"] is False

    def test_format_duration(self):
        from src.services.cola_key_manager import _format_duration
        assert _format_duration(0) == "已过期"
        assert _format_duration(30) == "30秒"
        assert _format_duration(90) == "1分30秒"
        assert _format_duration(3700) == "1小时1分"
        assert _format_duration(90000) == "1天1小时"

    def test_get_cola_key_convenience(self):
        from src.services.cola_key_manager import get_cola_key
        # Without COLA_APP_KEY set, should return None
        key = get_cola_key()
        assert key is None

    def test_get_status_convenience(self):
        from src.services.cola_key_manager import get_status
        status = get_status()
        assert isinstance(status, dict)
        assert "configured" in status
