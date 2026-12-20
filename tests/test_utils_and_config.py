# -*- coding: utf-8 -*-
"""工具函数和配置测试"""
import os
import sys
import logging
from datetime import datetime, timedelta
import pytest
from unittest.mock import patch
from pathlib import Path

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


class TestConfigValidation:
    """配置校验测试"""

    def test_validate_config_missing_api_key(self):
        with patch.dict(os.environ, {"LLM_API_KEY": "", "SKIP_CONFIG_VALIDATION": "1"}):
            from src.config import validate_config, LLM_API_KEY
            with patch("src.config.LLM_API_KEY", ""):
                with pytest.raises(SystemExit):
                    validate_config()

    def test_validate_config_example_key(self):
        from src.config import validate_config
        with patch("src.config.LLM_API_KEY", "sk-your-example-key"):
            with pytest.raises(SystemExit):
                validate_config()

    def test_validate_config_invalid_url(self):
        from src.config import validate_config
        with patch("src.config.LLM_API_KEY", "valid-key"):
            with patch("src.config.LLM_BASE_URL", "not-a-url"):
                with pytest.raises(SystemExit):
                    validate_config()

    def test_validate_config_success(self):
        from src.config import validate_config
        with patch("src.config.LLM_API_KEY", "valid-api-key"):
            with patch("src.config.LLM_BASE_URL", "https://api.example.com/v1"):
                with patch("src.config.EMBEDDING_API_KEY", "valid-embed-key"):
                    validate_config()

    def test_validate_config_dev_default_jwt_ok(self):
        """本地开发：JWT 使用临时默认值不应拦截启动"""
        from src.config import validate_config
        with patch("src.config.LLM_API_KEY", "valid-api-key"):
            with patch("src.config.LLM_BASE_URL", "https://api.example.com/v1"):
                with patch("src.config.EMBEDDING_API_KEY", "valid-embed-key"):
                    with patch("src.config.APP_ENV", "development"):
                        with patch("src.config.IS_PRODUCTION", False):
                            with patch.dict(os.environ, {"JWT_SECRET_KEY": "change-me-use-openssl-rand-hex-32"}):
                                validate_config()

    def test_validate_config_prod_default_jwt_blocks(self):
        """生产环境：JWT 仍为默认值时必须拒绝启动"""
        from src.config import validate_config
        with patch("src.config.LLM_API_KEY", "valid-api-key"):
            with patch("src.config.LLM_BASE_URL", "https://api.example.com/v1"):
                with patch("src.config.EMBEDDING_API_KEY", "valid-embed-key"):
                    with patch("src.config.APP_ENV", "production"):
                        with patch("src.config.IS_PRODUCTION", True):
                            with patch.dict(os.environ, {"JWT_SECRET_KEY": "change-me-use-openssl-rand-hex-32"}):
                                with pytest.raises(SystemExit):
                                    validate_config()

    def test_config_has_required_fields(self):
        from src import config
        assert hasattr(config, "BASE_DIR")
        assert hasattr(config, "DATA_DIR")
        assert hasattr(config, "PDF_DIR")
        assert hasattr(config, "DB_PATH")
        assert hasattr(config, "LLM_API_KEY")
        assert hasattr(config, "LLM_MODEL")
        assert hasattr(config, "MAX_UPLOAD_SIZE_MB")
        assert hasattr(config, "ALLOWED_EXTENSIONS")

    def test_upload_limits(self):
        from src.config import MAX_UPLOAD_SIZE_MB, ALLOWED_EXTENSIONS
        assert MAX_UPLOAD_SIZE_MB > 0
        assert ".pdf" in ALLOWED_EXTENSIONS


class TestLoggingConfig:
    """日志配置测试"""

    def test_setup_logging_console_only(self):
        from src.utils.logging_config import setup_logging
        setup_logging(log_level="DEBUG")

    def test_setup_logging_with_file(self, tmp_path):
        from src.utils.logging_config import setup_logging
        log_file = str(tmp_path / "test.log")
        setup_logging(log_level="INFO", log_file=log_file)
        assert Path(log_file).parent.exists()

    def test_setup_logging_invalid_level(self):
        from src.utils.logging_config import setup_logging
        setup_logging(log_level="INVALID")

    def test_default_log_retention_days_is_7(self):
        from src.utils.logging_config import DEFAULT_LOG_RETENTION_DAYS
        assert DEFAULT_LOG_RETENTION_DAYS == 7

    def test_daily_handler_drops_lines_older_than_retention(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "app.log"
        now = datetime.now()
        old = now - timedelta(days=10)
        recent = now - timedelta(hours=1)
        log_file.write_text(
            "%s [INFO] old: ancient\n%s [INFO] new: fresh\n"
            % (old.strftime("%Y-%m-%d %H:%M:%S"), recent.strftime("%Y-%m-%d %H:%M:%S")),
            encoding="utf-8",
        )

        handler = DailyRetentionFileHandler(str(log_file), retention_days=7)
        handler.close()

        content = log_file.read_text(encoding="utf-8")
        assert "fresh" in content
        assert "ancient" not in content

    def test_daily_handler_keeps_multiline_continuation(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "multi.log"
        now = datetime.now()
        old = now - timedelta(days=30)
        log_file.write_text(
            "%s [ERROR] old: boom\n"
            "Traceback (most recent call last):\n"
            '  File "x.py", line 1\n'
            "%s [INFO] new: ok\n"
            % (old.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")),
            encoding="utf-8",
        )

        handler = DailyRetentionFileHandler(str(log_file), retention_days=7)
        handler.close()

        content = log_file.read_text(encoding="utf-8")
        assert "ok" in content
        assert "boom" not in content
        assert "Traceback" not in content

    def test_daily_handler_drops_leading_orphan_continuation(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "orphan.log"
        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        log_file.write_text("^^^^^^^^^^^^^^^^\n%s [INFO] new: ok\n" % stamp, encoding="utf-8")

        handler = DailyRetentionFileHandler(str(log_file), retention_days=7)
        handler.close()

        assert log_file.read_text(encoding="utf-8") == "%s [INFO] new: ok\n" % stamp

    def test_daily_handler_keeps_file_without_timestamps(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "other.log"
        original = "not a timestamped log\nstill here\n"
        log_file.write_text(original, encoding="utf-8")

        handler = DailyRetentionFileHandler(str(log_file), retention_days=7)
        handler.close()

        assert log_file.read_text(encoding="utf-8") == original

    def test_daily_handler_enforces_size_cap(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "cap.log"
        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        with log_file.open("w", encoding="utf-8") as f:
            for i in range(500):
                f.write("%s [INFO] t: %s %d\n" % (stamp, "x" * 200, i))

        handler = DailyRetentionFileHandler(
            str(log_file), retention_days=7, max_bytes=4096
        )
        handler.close()

        assert log_file.stat().st_size <= 4096
        assert " 499" in log_file.read_text(encoding="utf-8")

    def test_size_cap_never_splits_a_line(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "huge.log"
        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        log_file.write_text("%s [INFO] t: %s\n" % (stamp, "x" * 5000), encoding="utf-8")

        handler = DailyRetentionFileHandler(
            str(log_file), retention_days=7, max_bytes=1024
        )
        handler.close()

        assert "x" * 5000 in log_file.read_text(encoding="utf-8")

    def test_retention_days_from_env(self, tmp_path, monkeypatch):
        from src.utils.logging_config import DailyRetentionFileHandler, setup_logging
        monkeypatch.setenv("LOG_RETENTION_DAYS", "3")
        setup_logging(log_level="INFO", log_file=str(tmp_path / "env.log"))

        handlers = [
            h for h in logging.getLogger().handlers
            if isinstance(h, DailyRetentionFileHandler)
        ]
        assert handlers
        assert handlers[0].retention_days == 3

    def test_retention_days_invalid_env_falls_back(self, tmp_path, monkeypatch):
        from src.utils.logging_config import (
            DEFAULT_LOG_RETENTION_DAYS,
            DailyRetentionFileHandler,
            setup_logging,
        )
        monkeypatch.setenv("LOG_RETENTION_DAYS", "not-a-number")
        setup_logging(log_level="INFO", log_file=str(tmp_path / "fallback.log"))

        handlers = [
            h for h in logging.getLogger().handlers
            if isinstance(h, DailyRetentionFileHandler)
        ]
        assert handlers
        assert handlers[0].retention_days == DEFAULT_LOG_RETENTION_DAYS

    def test_log_max_mb_from_env(self, tmp_path, monkeypatch):
        from src.utils.logging_config import DailyRetentionFileHandler, setup_logging
        monkeypatch.setenv("LOG_MAX_MB", "3")
        setup_logging(log_level="INFO", log_file=str(tmp_path / "mb.log"))

        handlers = [
            h for h in logging.getLogger().handlers
            if isinstance(h, DailyRetentionFileHandler)
        ]
        assert handlers
        assert handlers[0].max_bytes == 3 * 1024 * 1024

    def test_prunes_when_day_changes(self, tmp_path):
        from src.utils.logging_config import DailyRetentionFileHandler
        log_file = tmp_path / "day.log"
        now = datetime.now()
        stale = now - timedelta(days=2)
        log_file.write_text(
            "%s [INFO] old: stale\n" % stale.strftime("%Y-%m-%d %H:%M:%S"),
            encoding="utf-8",
        )

        handler = DailyRetentionFileHandler(str(log_file), retention_days=7)
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        logger = logging.getLogger("test.daily")
        logger.propagate = False
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        try:
            handler.retention_days = 1
            handler._current_day = (now - timedelta(days=1)).date()
            logger.info("today line")
        finally:
            logger.removeHandler(handler)
            handler.close()

        content = log_file.read_text(encoding="utf-8")
        assert "today line" in content
        assert "stale" not in content


class TestHealthCheck:
    """健康检查测试"""

    def test_health_endpoint(self, client):
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "checks" in data

    def test_health_database_check(self, client):
        response = client.get("/api/health")
        data = response.json()
        assert "database" in data["checks"]

    def test_health_llm_check(self, client):
        response = client.get("/api/health")
        data = response.json()
        assert "llm_api" in data["checks"]

    def test_health_data_dir_check(self, client):
        response = client.get("/api/health")
        data = response.json()
        assert "data_dir" in data["checks"]

    def test_health_cola_key_check(self, client):
        """健康检查暴露 ColaKey 状态；未配置时不应把整体判为降级"""
        response = client.get("/api/health")
        data = response.json()
        assert "cola_key" in data["checks"]
        assert data["checks"]["cola_key"] in ("ok", "error", "not_configured")

    def test_health_degrades_when_cola_key_alerting(self, client):
        """ColaKey 连续失败告警时，健康检查整体状态降级"""
        from src.services.cola_key_manager import get_manager
        mgr = get_manager()
        # CI / 全新环境没有配置 ColaKey：健康检查会先判 not_configured。
        # 告警语义只在「已配置但连续失败」时成立，所以这里要完整模拟
        # 一个已配置且正在告警的管理器，而不是只改 _alerting。
        original = (mgr._alerting, mgr._app_key, mgr._uid)
        mgr._alerting = True
        mgr._app_key = "test-app-key"
        mgr._uid = "test-uid"
        try:
            data = client.get("/api/health").json()
            assert data["checks"]["cola_key"] == "error"
            assert data["status"] == "degraded"
        finally:
            mgr._alerting, mgr._app_key, mgr._uid = original

    def test_root_endpoint(self, client):
        response = client.get("/")
        assert response.status_code == 200
        # 有 frontend/dist 时 / 返回公开落地页(HTML)，未构建前端时返回 API 信息(JSON)
        if "text/html" in response.headers.get("content-type", ""):
            # 落地页不是 SPA 壳：不含挂载点，且带自身 canonical
            assert 'id="app"' not in response.text
            assert 'rel="canonical"' in response.text
        else:
            data = response.json()
            assert "message" in data
            assert "version" in data


class TestRateLimiter:
    """速率限制配置测试"""

    def test_rate_limiter_exists(self):
        from backend.rates import limiter
        assert limiter is not None

    def test_rate_constants(self):
        from backend.rates import (
            UPLOAD_LIMIT, EXTRACTION_LIMIT,
            COMPARISON_LIMIT, CHAT_LIMIT,
        )
        assert "minute" in UPLOAD_LIMIT
        assert "minute" in EXTRACTION_LIMIT
        assert "minute" in COMPARISON_LIMIT
        assert "minute" in CHAT_LIMIT


class TestDepsModule:
    """依赖注入模块测试"""

    def test_require_auth_import(self):
        from backend.deps import require_auth
        assert callable(require_auth)

    def test_require_quota_import(self):
        from backend.deps import require_quota
        assert callable(require_quota)

def test_provider_env_defaults(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "qwen3.7-flash")
    monkeypatch.delenv("EXTRACTION_MODEL", raising=False)
    monkeypatch.delenv("COMPARISON_BASE_URL", raising=False)
    import importlib
    import src.config as cfg
    cfg = importlib.reload(cfg)
    assert cfg.LLM_MODEL == "qwen3.7-flash"
    assert cfg.EXTRACTION_MODEL == "qwen3.7-plus"
    assert cfg.COMPARISON_BASE_URL == ""
    assert cfg.COMPARISON_MODEL == "qwen3.7-plus"


def test_hard_upload_cap_covers_enterprise_quota():
    """全局硬闸不能比企业版单篇配额更紧，否则企业版配额永远用不满"""
    from src.config import MAX_UPLOAD_SIZE_MB
    from src.services.database import QUOTA_LIMITS

    assert MAX_UPLOAD_SIZE_MB >= QUOTA_LIMITS["max_file_size_mb"]["enterprise"]

def test_comparison_cache_master_switch_off(monkeypatch):
    """对比缓存总开关关闭时，所有对比缓存机制强制失效"""
    monkeypatch.setenv("COMPARISON_CACHE_ENABLED", "0")
    monkeypatch.setenv("COMPARISON_RESULT_CACHE_ENABLED", "1")
    monkeypatch.setenv("PAPER_PROFILE_ENABLED", "1")
    monkeypatch.setenv("PAPER_RETRIEVAL_CACHE_ENABLED", "1")
    monkeypatch.setenv("PAPER_COLUMN_CACHE_ENABLED", "1")
    import importlib
    import src.config as cfg
    cfg = importlib.reload(cfg)
    assert cfg.COMPARISON_CACHE_ENABLED is False
    assert cfg.COMPARISON_RESULT_CACHE_ENABLED is False
    assert cfg.PAPER_PROFILE_ENABLED is False
    assert cfg.PAPER_RETRIEVAL_CACHE_ENABLED is False
    assert cfg.PAPER_COLUMN_CACHE_ENABLED is False
    assert "comparison" not in cfg.LLM_CACHE_FLOWS
    assert "comparison_column" not in cfg.LLM_CACHE_FLOWS
    assert "profile" not in cfg.LLM_CACHE_FLOWS
    assert "extraction" in cfg.LLM_CACHE_FLOWS


def test_comparison_cache_master_switch_on_respects_sub_flags(monkeypatch):
    """对比缓存总开关开启时，各子开关按环境变量独立生效"""
    monkeypatch.setenv("COMPARISON_CACHE_ENABLED", "1")
    monkeypatch.setenv("COMPARISON_RESULT_CACHE_ENABLED", "0")
    monkeypatch.setenv("PAPER_PROFILE_ENABLED", "1")
    monkeypatch.setenv("PAPER_RETRIEVAL_CACHE_ENABLED", "0")
    monkeypatch.setenv("PAPER_COLUMN_CACHE_ENABLED", "1")
    import importlib
    import src.config as cfg
    cfg = importlib.reload(cfg)
    assert cfg.COMPARISON_CACHE_ENABLED is True
    assert cfg.COMPARISON_RESULT_CACHE_ENABLED is False
    assert cfg.PAPER_PROFILE_ENABLED is True
    assert cfg.PAPER_RETRIEVAL_CACHE_ENABLED is False
    assert cfg.PAPER_COLUMN_CACHE_ENABLED is True
    assert "comparison" in cfg.LLM_CACHE_FLOWS
    assert "comparison_column" in cfg.LLM_CACHE_FLOWS
    assert "profile" in cfg.LLM_CACHE_FLOWS
    assert "extraction" in cfg.LLM_CACHE_FLOWS
