# -*- coding: utf-8 -*-
"""在线支付开关（PAYMENT_ENABLED）与测试库隔离。

背景：商户号未审批期间，线上产生过 2 笔 ``code_url`` 为空、10 分钟后超时
关闭的僵尸订单——用户点「升级 Pro」→ 扫一张永远扫不出来的二维码 → 放弃。
本文件锁定修复后的行为：

- 支付关闭时 ``/plans`` 暴露 ``enabled=false`` + 人工开通联系方式；
- 支付关闭时 ``create-order`` 返回 503，且**不落库任何订单**；
- 打开开关后原支付链路行为不变（商户号下来只需改环境变量）；
- 测试进程不得写入生产库。
"""
import os
from pathlib import Path

import pytest

from src import config
from src.services import database as db

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

# 单用户订单计数的起点（统计全部历史订单）
_EPOCH = "1970-01-01T00:00:00"


@pytest.fixture
def payment_disabled(monkeypatch):
    monkeypatch.setattr(config, "PAYMENT_ENABLED", False, raising=False)
    from backend.rates import limiter

    monkeypatch.setattr(limiter, "enabled", False)


@pytest.fixture
def payment_enabled(monkeypatch):
    monkeypatch.setattr(config, "PAYMENT_ENABLED", True, raising=False)
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", True, raising=False)
    from backend.rates import limiter

    monkeypatch.setattr(limiter, "enabled", False)


# ══════════════════════════════════════════════════════════════
# /plans 暴露开关状态与联系方式
# ══════════════════════════════════════════════════════════════


def test_plans_exposes_disabled_flag(client, payment_disabled, monkeypatch):
    monkeypatch.setattr(config, "CONTACT_WECHAT_ID", "litlens-support", raising=False)
    monkeypatch.setattr(config, "CONTACT_QR_IMAGE", "https://example.com/qr.png", raising=False)

    body = client.get("/api/payment/plans").json()
    assert body["enabled"] is False
    assert body["contact"] == {
        "wechat_id": "litlens-support",
        "qr_image": "https://example.com/qr.png",
    }
    # 套餐信息仍然返回：开关打开后前端无需改动
    assert any(p["plan"] == "pro" for p in body["plans"])


def test_plans_exposes_enabled_flag(client, payment_enabled):
    body = client.get("/api/payment/plans").json()
    assert body["enabled"] is True


def test_plans_contact_defaults_to_empty(client, payment_disabled, monkeypatch):
    monkeypatch.setattr(config, "CONTACT_WECHAT_ID", "", raising=False)
    monkeypatch.setattr(config, "CONTACT_QR_IMAGE", "", raising=False)
    body = client.get("/api/payment/plans").json()
    assert body["contact"] == {"wechat_id": "", "qr_image": ""}


def test_plans_keeps_existing_shape(client, payment_disabled):
    """新增字段不能破坏既有契约（前端旧版本仍按 channels/plans 渲染）。"""
    body = client.get("/api/payment/plans").json()
    assert isinstance(body["channels"], list)
    assert isinstance(body["plans"], list)
    assert {"enabled", "contact", "channels", "plans"} <= set(body)


# ══════════════════════════════════════════════════════════════
# 支付关闭时不得产生订单
# ══════════════════════════════════════════════════════════════


def test_create_order_rejected_when_payment_disabled(
    auth_client, payment_disabled, populated_db
):
    user_id = populated_db["user_id"]
    before = db.count_user_orders_since(user_id, _EPOCH)

    resp = auth_client.post(
        "/api/payment/create-order", json={"plan": "pro", "period": "monthly"}
    )

    assert resp.status_code == 503, resp.text
    assert "尚未开放" in resp.text or "not available" in resp.text
    assert db.count_user_orders_since(user_id, _EPOCH) == before, (
        "支付关闭时不应落库任何订单"
    )


def test_create_order_rejected_for_alipay_too(auth_client, payment_disabled, populated_db):
    """支付宝渠道同样必须被 503 拦下（不能只拦 wechat）。"""
    user_id = populated_db["user_id"]
    before = db.count_user_orders_since(user_id, _EPOCH)

    resp = auth_client.post(
        "/api/payment/create-order",
        json={"plan": "pro", "period": "yearly", "channel": "alipay"},
    )

    assert resp.status_code == 503, resp.text
    assert db.count_user_orders_since(user_id, _EPOCH) == before


def test_create_order_works_when_payment_enabled(auth_client, payment_enabled):
    """开关打开后原行为不变。"""
    resp = auth_client.post(
        "/api/payment/create-order", json={"plan": "pro", "period": "monthly"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["order"]["amount_fen"] == 1990


def test_env_example_defaults_payment_to_off():
    """部署默认必须是关闭：商户号下来之前线上不能出现假二维码。

    config.PAYMENT_ENABLED 在测试进程里被 conftest 置为 1，
    所以这里校验「部署模板」的默认值，而不是运行时的值。
    """
    env_example = Path(__file__).resolve().parent.parent / ".env.example"
    text = env_example.read_text(encoding="utf-8")
    assert "PAYMENT_ENABLED=0" in text
    assert "PAYMENT_ENABLED=1" not in text


# ══════════════════════════════════════════════════════════════
# 测试库隔离（防止监控数据写进生产库）
# ══════════════════════════════════════════════════════════════


def test_db_path_points_to_session_temp_dir():
    """conftest 已把默认库指向临时目录，生产 literature.db 不应被测试使用。"""
    from tests.conftest import _SESSION_DB_DIR

    assert Path(db.DB_PATH).parent == Path(_SESSION_DB_DIR)
    assert "litlens-test-db-" in str(db.DB_PATH)


def test_monitor_writes_to_isolated_db(tmp_path, monkeypatch):
    """监控落库走 database.DB_PATH：切到临时库后不得出现在其它路径。"""
    from src.services.data_flow_monitor import data_flow_monitor as dfm

    isolated = tmp_path / "monitor.db"
    monkeypatch.setattr(db, "DB_PATH", isolated, raising=False)

    dfm.record("auth", "register", user_id="u-monitor", status="success")
    dfm.flush(timeout=10)

    import sqlite3

    with sqlite3.connect(str(isolated)) as conn:
        rows = conn.execute(
            "SELECT flow, action FROM data_flow_events WHERE user_id = 'u-monitor'"
        ).fetchall()
    assert rows == [("auth", "register")]
