# -*- coding: utf-8 -*-
"""支付接口端到端测试（MOCK 模式，离线，无需真实商户号）"""
import json
import os

import pytest

from src import config
from backend.rates import limiter
from src.services import alipay as alipay_svc
from src.services import payment as pay_svc

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


@pytest.fixture(autouse=True)
def _enable_mock(monkeypatch):
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", True)
    # 支付测试需要连续创建多个订单，关闭限流避免误触发 10/分钟
    monkeypatch.setattr(limiter, "enabled", False)


def test_plans_endpoint(client):
    resp = client.get("/api/payment/plans")
    assert resp.status_code == 200
    body = resp.json()
    # 支付宝默认关闭：channels 只包含 wechat
    assert body["channels"] == ["wechat"]
    plans = body["plans"]
    assert any(p["plan"] == "pro" for p in plans)
    # 企业版默认隐藏
    assert all(p["plan"] != "enterprise" for p in plans)
    pro = next(p for p in plans if p["plan"] == "pro")
    periods = {x["period"]: x for x in pro["periods"]}
    assert set(periods) == {"monthly", "half_yearly", "yearly"}
    assert periods["monthly"]["amount_fen"] == 1990
    assert periods["yearly"]["price_yuan"] == 168.0


def test_plan_period_config():
    assert config.get_plan_period("pro", "monthly")["price_yuan"] == 19.9
    assert config.get_plan_period("pro", "yearly")["months"] == 12
    assert config.get_plan_period("pro", "weekly") is None
    assert config.get_plan_period("nope", "once") is None
    # 企业版配置仍存在（后端保留），只是 /plans 不展示
    assert config.get_plan_period("enterprise", "once")["price_yuan"] == 199.0


def test_create_order_with_period(auth_client):
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "yearly"})
    assert resp.status_code == 200, resp.text
    order = resp.json()["order"]
    assert order["period"] == "yearly"
    assert order["months"] == 12
    assert order["amount_fen"] == 16800


def test_create_order_invalid_period(auth_client):
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "weekly"})
    assert resp.status_code == 400


def test_create_order_default_period_fallback(auth_client):
    """旧请求不带 period：pro 回退第一个周期 monthly，金额不变"""
    resp = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
    assert resp.status_code == 200, resp.text
    order = resp.json()["order"]
    assert order["period"] == "monthly"
    assert order["amount_fen"] == 1990


def test_paid_sets_plan_expiry_for_period_order(auth_client, populated_db, monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "yearly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    db = populated_db["db"]
    user = db.get_user_by_id(populated_db["user_id"])
    assert user["plan"] == "pro"
    assert user["plan_expires_at"]  # 已设置到期时间
    order2 = db.get_payment_order(order["id"])
    assert order2["plan_expires_at"] == user["plan_expires_at"]
    assert order2["months"] == 12


def test_usage_reflects_effective_plan(auth_client, populated_db, monkeypatch):
    from datetime import datetime, timedelta
    db = populated_db["db"]
    past = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    with db.get_connection() as conn:
        conn.execute("UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?",
                     (past, populated_db["user_id"]))
        conn.commit()
    resp = auth_client.get("/api/auth/usage")
    assert resp.status_code == 200
    assert resp.json()["plan"] == "free"


def test_refund_denied_when_used(auth_client, monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    # 支付后发生消耗型操作（对话消息计数）
    from src.services import database as db_mod
    from datetime import datetime, timedelta
    # 支付时刻回拨 1 小时，保证随后的消耗记录确定晚于 paid_at（仍属同一自然日）
    db_mod.update_payment_order(
        order["id"], paid_at=(datetime.now() - timedelta(hours=1)).isoformat()
    )
    db_mod.create_chat_session("refund-usage-sess", "test-user-001", "t")
    db_mod.save_chat_message("refund-usage-sess", "user", "hi")
    db_mod.increment_usage("test-user-001", "chat_messages_per_day")
    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 400, r.text
    assert "已使用" in r.json()["detail"] or "used" in r.json()["detail"]


def test_refund_allowed_when_unused(auth_client, monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 200, r.text


def _make_usage(db, user_id, kind, paper_id=""):
    """按类型写入一条消耗型记录：当日用量计数 + 带时间戳的记录行"""
    from datetime import datetime
    if kind == "upload":
        db.add_paper(paper_id="usage-paper", user_id=user_id, title="Usage paper",
                     filename="usage.pdf", filepath="/tmp/usage.pdf")
        db.increment_usage(user_id, "papers")
    elif kind == "extraction":
        db.add_paper(paper_id="usage-paper", user_id=user_id, title="Usage paper",
                     filename="usage.pdf", filepath="/tmp/usage.pdf")
        with db.get_connection() as conn:
            # 论文上传时间固定在远古，确保本用例只由抽取记录决定是否已使用
            conn.execute("UPDATE papers SET upload_time = ? WHERE id = ?",
                         ("2020-01-01T00:00:00", "usage-paper"))
            conn.execute(
                "INSERT INTO extractions (id, paper_id, extracted_data, extract_time)"
                " VALUES (?, ?, ?, ?)",
                ("usage-ex", "usage-paper", "{}", datetime.now().isoformat()),
            )
            conn.commit()
        db.increment_usage(user_id, "extractions_per_day")
    elif kind == "comparison":
        db.save_comparison(user_id, [paper_id], {"report": "r", "citations": {}})
        db.increment_usage(user_id, "comparisons_per_day")
    elif kind == "chat":
        db.create_chat_session("usage-sess", user_id, "t")
        db.save_chat_message("usage-sess", "user", "hi")
        db.increment_usage(user_id, "chat_messages_per_day")


@pytest.mark.parametrize("kind", ["upload", "extraction", "comparison", "chat"])
def test_refund_allowed_when_usage_only_before_payment(auth_client, populated_db, monkeypatch, kind):
    """支付前产生的消耗（同一自然日）不算支付后使用，允许退款"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    db = populated_db["db"]
    _make_usage(db, populated_db["user_id"], kind, populated_db["paper_id"])

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")

    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("kind", ["upload", "extraction", "comparison", "chat"])
def test_refund_denied_when_usage_after_payment(auth_client, populated_db, monkeypatch, kind):
    """支付后产生的消耗（同一自然日）仍算已使用，拒绝退款"""
    from datetime import datetime, timedelta
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    # 回拨支付时刻 1 小时，保证随后的消耗记录确定晚于 paid_at（仍属同一自然日）
    db.update_payment_order(
        order["id"], paid_at=(datetime.now() - timedelta(hours=1)).isoformat()
    )
    _make_usage(db, populated_db["user_id"], kind, populated_db["paper_id"])

    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 400, r.text


def test_refund_denied_when_usage_on_later_day(auth_client, populated_db, monkeypatch):
    """支付后次日产生用量：拒绝退款"""
    from datetime import datetime, timedelta
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    with db.get_connection() as conn:
        conn.execute(
            "INSERT INTO user_usage (user_id, action, count, period_start, period_end)"
            " VALUES (?, 'extractions_per_day', 1, ?, ?)",
            (populated_db["user_id"], tomorrow, tomorrow),
        )
        conn.commit()

    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 400, r.text


def test_me_returns_free_after_alipay_full_refund(auth_client, monkeypatch):
    """退款成功后 /auth/me 立即返回 free，前端据此把 Pro 状态刷回免费版"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"

    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_wechat_async_refund_query_downgrades_plan(auth_client, populated_db, monkeypatch):
    """微信退款受理中（PROCESSING）时仍为 Pro，主动查单确认 SUCCESS 后应降级为 free"""
    from src.services import payment as pay_mod
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})
    monkeypatch.setattr(pay_mod, "query_refund",
                        lambda *a, **k: {"status": "SUCCESS", "refund_id": "R1"})
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    populated_db["db"].mark_payment_order_paid(order["out_trade_no"], "T1", "")

    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    refund = r.json()["refund"]
    assert refund["status"] == "PROCESSING"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"

    r2 = auth_client.post(f"/api/payment/orders/{order['id']}/refunds/{refund['id']}/query")
    assert r2.json()["refund"]["status"] == "SUCCESS"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_reconcile_pending_refunds_downgrades_plan(auth_client, populated_db, monkeypatch):
    """周期性对账：退款单仍为 PROCESSING 但渠道已成功时，应同步为 SUCCESS 并降级为 free"""
    from backend.routes.payment import reconcile_pending_refunds
    from src.services import payment as pay_mod
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})
    monkeypatch.setattr(pay_mod, "query_refund",
                        lambda *a, **k: {"status": "SUCCESS", "refund_id": "R1"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    populated_db["db"].mark_payment_order_paid(order["out_trade_no"], "T1", "")
    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"

    assert reconcile_pending_refunds() == 1
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_reconcile_pending_refunds_keeps_processing(auth_client, populated_db, monkeypatch):
    """周期性对账：渠道仍处理中时保持 PROCESSING，不误降级"""
    from backend.routes.payment import reconcile_pending_refunds
    from src.services import payment as pay_mod
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})
    monkeypatch.setattr(pay_mod, "query_refund",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    populated_db["db"].mark_payment_order_paid(order["out_trade_no"], "T1", "")
    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})

    assert reconcile_pending_refunds() == 0
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_refund_request_revokes_membership_immediately(auth_client, populated_db, monkeypatch):
    """点击申请退款即撤销会员时长：不等渠道到账，订单转已退款、套餐回落免费版"""
    from src.services import payment as pay_mod
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    populated_db["db"].mark_payment_order_paid(order["out_trade_no"], "T1", "")
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"

    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.json()["refund"]["status"] == "PROCESSING"
    assert r.json()["order"]["status"] == "REFUNDED"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_refund_abnormal_restores_membership(auth_client, populated_db, monkeypatch):
    """渠道退款异常/关闭时把会员时长还回去，避免用户既没收到退款又丢了会员"""
    from src.services import payment as pay_mod
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})
    monkeypatch.setattr(pay_mod, "query_refund",
                        lambda *a, **k: {"status": "ABNORMAL", "refund_id": "R1"})
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    refund = r.json()["refund"]
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"

    auth_client.post(f"/api/payment/orders/{order['id']}/refunds/{refund['id']}/query")
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"
    assert db.get_payment_order(order["id"])["status"] == "PAID"


def test_me_returns_free_after_wechat_full_refund(auth_client, monkeypatch):
    """微信渠道退款成功后 /auth/me 立即返回 free"""
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"

    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_refund_revokes_this_order_duration(auth_client, populated_db, monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    db = populated_db["db"]
    # 第一次买 12 个月
    r1 = auth_client.post("/api/payment/create-order",
                          json={"plan": "pro", "period": "yearly", "channel": "alipay"})
    o1 = r1.json()["order"]
    auth_client.post(f"/api/payment/orders/{o1['id']}/mock-pay")
    # 第二次买 6 个月（叠加）
    r2 = auth_client.post("/api/payment/create-order",
                          json={"plan": "pro", "period": "half_yearly", "channel": "alipay"})
    o2 = r2.json()["order"]
    auth_client.post(f"/api/payment/orders/{o2['id']}/mock-pay")
    user = db.get_user_by_id(populated_db["user_id"])
    assert user["plan"] == "pro"
    expiry_before = user["plan_expires_at"]
    # 退款第二单：撤销其 6 个月贡献，第一单 12 个月保留
    auth_client.post(f"/api/payment/orders/{o2['id']}/refund", json={"reason": "test"})
    from src.services.payment import add_months
    user = db.get_user_by_id(populated_db["user_id"])
    assert user["plan"] == "pro"
    assert user["plan_expires_at"] != expiry_before  # 到期时间缩短
    # 剩余时长按第一单的支付时间起算（不是从「现在」重新起算）
    assert user["plan_expires_at"] == add_months(
        db.get_payment_order(o1["id"])["paid_at"], 12
    )


def test_refund_all_orders_downgrades_to_free(auth_client, populated_db, monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    db = populated_db["db"]
    r1 = auth_client.post("/api/payment/create-order",
                          json={"plan": "pro", "period": "monthly", "channel": "alipay"})
    o1 = r1.json()["order"]
    auth_client.post(f"/api/payment/orders/{o1['id']}/mock-pay")
    auth_client.post(f"/api/payment/orders/{o1['id']}/refund", json={"reason": "test"})
    user = db.get_user_by_id(populated_db["user_id"])
    assert user["plan"] == "free"
    assert user["plan_expires_at"] == ""


def test_alipay_disabled_rejects_channel(auth_client, monkeypatch):
    """支付宝开关关闭时，创建支付宝订单应被拒绝"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", False)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    assert resp.status_code == 403, resp.text
    assert "关闭" in resp.json()["detail"] or "disabled" in resp.json()["detail"]


def test_create_order_requires_auth(client):
    resp = client.post("/api/payment/create-order", json={"plan": "pro"})
    assert resp.status_code == 401


def test_create_order_invalid_plan(auth_client):
    resp = auth_client.post("/api/payment/create-order", json={"plan": "nope"})
    assert resp.status_code == 400


def test_full_mock_payment_flow(auth_client, populated_db):
    user_id = populated_db["user_id"]
    resp = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    order = body["order"]
    assert order["status"] == "PENDING"
    assert order["amount_fen"] == 1990
    assert body["code_url"].startswith("weixin://")

    # 查单：mock 下未支付返回 NOTPAY
    q = auth_client.post(f"/api/payment/orders/{order['id']}/query")
    assert q.status_code == 200
    assert q.json()["order"]["status"] == "PENDING"

    # 模拟支付成功
    m = auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    assert m.status_code == 200
    assert m.json()["order"]["status"] == "PAID"

    # 套餐升级
    user = populated_db["db"].get_user_by_id(user_id)
    assert user["plan"] == "pro"


def test_close_order_flow(auth_client):
    resp = auth_client.post("/api/payment/create-order", json={"plan": "enterprise"})
    assert resp.status_code == 200, resp.text
    order_id = resp.json()["order"]["id"]
    c = auth_client.post(f"/api/payment/orders/{order_id}/close")
    assert c.status_code == 200
    assert c.json()["order"]["status"] == "CLOSED"


def test_notify_requires_resource(client):
    resp = client.post("/api/payment/notify", json={})
    assert resp.status_code == 400
    assert resp.json()["code"] == "FAIL"


def test_refund_flow(auth_client, populated_db):
    resp = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
    order_id = resp.json()["order"]["id"]
    auth_client.post(f"/api/payment/orders/{order_id}/mock-pay")

    r = auth_client.post(f"/api/payment/orders/{order_id}/refund", json={"reason": "测试退款"})
    assert r.status_code == 200, r.text
    refund = r.json()["refund"]
    assert refund["status"] == "SUCCESS"
    assert r.json()["order"]["status"] == "REFUNDED"

    # 重复退款被拒
    r2 = auth_client.post(f"/api/payment/orders/{order_id}/refund", json={})
    assert r2.status_code == 400

    # 退款列表
    lst = auth_client.get(f"/api/payment/orders/{order_id}/refunds")
    assert len(lst.json()["refunds"]) == 1

    # 查询退款状态
    q = auth_client.post(f"/api/payment/orders/{order_id}/refunds/{refund['id']}/query")
    assert q.status_code == 200
    assert q.json()["refund"]["status"] == "SUCCESS"


def test_refund_requires_paid(auth_client):
    resp = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
    order_id = resp.json()["order"]["id"]
    r = auth_client.post(f"/api/payment/orders/{order_id}/refund", json={})
    assert r.status_code == 400


def test_notify_refund_success(auth_client, populated_db):
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
    order = resp.json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    # 手工造一条处理中的退款单，模拟微信异步退款回调
    refund = db.create_refund(order["id"], populated_db["user_id"], "RFNOTIFY123", order["amount_fen"], "")

    payload = {
        "id": "EV-1",
        "event_type": "REFUND.SUCCESS",
        "resource_type": "encrypt-resource",
        "resource": {
            "algorithm": "AEAD_AES_256_GCM",
            "original_type": "refund",
            "plaintext": json.dumps(
                {"out_refund_no": "RFNOTIFY123", "refund_id": "WX-REFUND-1", "status": "SUCCESS"}
            ),
        },
    }
    r = auth_client.post("/api/payment/notify", json=payload)
    assert r.status_code == 200
    assert db.get_refund(refund["id"])["status"] == "SUCCESS"
    assert db.get_payment_order(order["id"])["status"] == "REFUNDED"


def test_close_expired_orders(auth_client, populated_db):
    from backend.routes.payment import close_expired_orders

    db = populated_db["db"]
    user_id = populated_db["user_id"]
    expired = db.create_payment_order(user_id, "WXEXPIRED01", "Pro 版", 1990, "pro",
                                      time_expire="2000-01-01T00:00:00+08:00")
    db.create_payment_order(user_id, "WXFRESH001", "Pro 版", 1990, "pro",
                            time_expire="2099-01-01T00:00:00+08:00")
    closed = close_expired_orders()
    assert closed >= 1
    assert db.get_payment_order(expired["id"])["status"] == "CLOSED"


def test_alipay_mock_full_flow(auth_client, populated_db, monkeypatch):
    """支付宝 MOCK：创建订单码订单 → 查单 → 模拟支付 → 套餐升级"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    user_id = populated_db["user_id"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    order = body["order"]
    assert order["status"] == "PENDING"
    assert order["channel"] == "alipay"
    assert order["amount_fen"] == 1990
    assert body["code_url"].startswith("alipay-sandbox://")

    # 查单：mock 下未支付返回 WAIT_BUYER_PAY
    q = auth_client.post(f"/api/payment/orders/{order['id']}/query")
    assert q.status_code == 200
    assert q.json()["order"]["status"] == "PENDING"

    # 模拟支付成功
    m = auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    assert m.status_code == 200
    assert m.json()["order"]["status"] == "PAID"

    user = populated_db["db"].get_user_by_id(user_id)
    assert user["plan"] == "pro"


def test_alipay_mock_close_and_refund(auth_client, monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "enterprise", "channel": "alipay"})
    assert resp.status_code == 200, resp.text
    order_id = resp.json()["order"]["id"]

    c = auth_client.post(f"/api/payment/orders/{order_id}/close")
    assert c.status_code == 200
    assert c.json()["order"]["status"] == "CLOSED"

    # 重新创建并支付后退款
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    order_id = resp.json()["order"]["id"]
    auth_client.post(f"/api/payment/orders/{order_id}/mock-pay")
    r = auth_client.post(f"/api/payment/orders/{order_id}/refund", json={"reason": "支付宝测试退款"})
    assert r.status_code == 200, r.text
    assert r.json()["refund"]["status"] == "SUCCESS"
    assert r.json()["order"]["status"] == "REFUNDED"


def test_alipay_refund_retry_reuses_out_refund_no(auth_client, monkeypatch):
    """退款幂等：处理中退款单重试复用同一 out_refund_no，不产生新退款单"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    order_id = resp.json()["order"]["id"]
    auth_client.post(f"/api/payment/orders/{order_id}/mock-pay")

    # 走真实退款分支：mock 返回未变更资金，退款单保持 PROCESSING
    monkeypatch.setattr(config, "ALIPAY_MOCK", False)
    monkeypatch.setattr(alipay_svc, "is_configured", lambda: True)
    monkeypatch.setattr(
        alipay_svc, "refund_order",
        lambda *a, **k: {"code": "10000", "msg": "Success",
                         "trade_no": "2026082522001400000000000005",
                         "fund_change": "N"},
    )

    r1 = auth_client.post(f"/api/payment/orders/{order_id}/refund",
                          json={"reason": "退款"})
    assert r1.status_code == 200
    refund1 = r1.json()["refund"]
    assert refund1["status"] == "PROCESSING"

    # 重试：复用同一退款单与 out_refund_no
    r2 = auth_client.post(f"/api/payment/orders/{order_id}/refund",
                          json={"reason": "重试退款"})
    assert r2.status_code == 200
    refund2 = r2.json()["refund"]
    assert refund2["id"] == refund1["id"]
    assert refund2["out_refund_no"] == refund1["out_refund_no"]

    lst = auth_client.get(f"/api/payment/orders/{order_id}/refunds")
    assert len(lst.json()["refunds"]) == 1


def test_alipay_notify_success(auth_client, populated_db, monkeypatch):
    """支付宝异步通知（MOCK 跳过验签）：TRADE_SUCCESS 更新订单并升级套餐"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    order = resp.json()["order"]

    r = auth_client.post("/api/payment/notify/alipay", data={
        "notify_type": "trade_status_sync",
        "notify_id": "alipay-notify-1",
        "out_trade_no": order["out_trade_no"],
        "trade_no": "2026082522001400000000000001",
        "trade_status": "TRADE_SUCCESS",
        "total_amount": "19.90",
        "app_id": "2019072600000001",
    })
    assert r.status_code == 200
    assert r.text == "success"
    assert populated_db["db"].get_payment_order(order["id"])["status"] == "PAID"

    # 幂等：重复通知仍返回 success
    r2 = auth_client.post("/api/payment/notify/alipay", data={
        "notify_type": "trade_status_sync",
        "notify_id": "alipay-notify-1",
        "out_trade_no": order["out_trade_no"],
        "trade_no": "2026082522001400000000000001",
        "trade_status": "TRADE_SUCCESS",
        "total_amount": "19.90",
        "app_id": "2019072600000001",
    })
    assert r2.status_code == 200
    assert r2.text == "success"


def test_alipay_notify_amount_mismatch(auth_client, monkeypatch):
    """支付宝异步通知金额不匹配：拒绝并返回 fail"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    order = resp.json()["order"]

    r = auth_client.post("/api/payment/notify/alipay", data={
        "out_trade_no": order["out_trade_no"],
        "trade_no": "2026082522001400000000000002",
        "trade_status": "TRADE_SUCCESS",
        "total_amount": "1.00",  # 与订单 19.90 不一致
        "app_id": "2019072600000001",
    })
    assert r.status_code == 400
    assert r.text == "fail"


def test_alipay_notify_seller_id_mismatch(auth_client, populated_db, monkeypatch):
    """支付宝异步通知 seller_id 不匹配（非 MOCK，绕过验签/配置）：拒绝；匹配时放行"""
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "channel": "alipay"})
    order = resp.json()["order"]

    # 非 MOCK 分支：绕过验签与已配置判断，直接校验 seller_id
    monkeypatch.setattr(config, "ALIPAY_MOCK", False)
    monkeypatch.setattr(config, "ALIPAY_APP_ID", "2019072600000001")
    monkeypatch.setattr(config, "ALIPAY_SELLER_ID", "2088000000000001")
    monkeypatch.setattr(alipay_svc, "is_configured", lambda: True)
    monkeypatch.setattr(alipay_svc, "verify_notify_signature", lambda params: True)

    r = auth_client.post("/api/payment/notify/alipay", data={
        "notify_type": "trade_status_sync",
        "notify_id": "alipay-notify-1",
        "out_trade_no": order["out_trade_no"],
        "trade_no": "2026082522001400000000000003",
        "trade_status": "TRADE_SUCCESS",
        "total_amount": "19.90",
        "app_id": "2019072600000001",
        "seller_id": "2088999999999999",  # 与配置不符
    })
    assert r.status_code == 400
    assert r.text == "fail"
    assert populated_db["db"].get_payment_order(order["id"])["status"] == "PENDING"

    # 匹配时正常放行并升级套餐
    r2 = auth_client.post("/api/payment/notify/alipay", data={
        "notify_type": "trade_status_sync",
        "notify_id": "alipay-notify-2",
        "out_trade_no": order["out_trade_no"],
        "trade_no": "2026082522001400000000000004",
        "trade_status": "TRADE_SUCCESS",
        "total_amount": "19.90",
        "app_id": "2019072600000001",
        "seller_id": "2088000000000001",
    })
    assert r2.status_code == 200
    assert r2.text == "success"
    assert populated_db["db"].get_payment_order(order["id"])["status"] == "PAID"


# === 支付/退款防刷限制 ===

def _paid_order(auth_client):
    """创建并模拟支付一笔订单，返回订单字典"""
    order = auth_client.post("/api/payment/create-order", json={"plan": "pro"}).json()["order"]
    auth_client.post(f"/api/payment/orders/{order['id']}/mock-pay")
    return order


def test_create_order_daily_limit(auth_client, monkeypatch):
    """下单防刷：超过单用户当日上限返回 429"""
    monkeypatch.setattr(config, "PAYMENT_ORDER_DAILY_LIMIT", 2)
    for _ in range(2):
        r = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
        assert r.status_code == 200, r.text
    r = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
    assert r.status_code == 429, r.text


def test_create_order_limit_disabled_when_zero(auth_client, monkeypatch):
    """限制置 0 表示不限制"""
    monkeypatch.setattr(config, "PAYMENT_ORDER_DAILY_LIMIT", 0)
    for _ in range(3):
        r = auth_client.post("/api/payment/create-order", json={"plan": "pro"})
        assert r.status_code == 200, r.text


def test_refund_daily_limit(auth_client, populated_db, monkeypatch):
    """退款防刷：当日退款申请超过上限返回 429，且订单保持已支付"""
    monkeypatch.setattr(config, "PAYMENT_REFUND_DAILY_LIMIT", 1)
    monkeypatch.setattr(config, "PAYMENT_REFUND_MONTHLY_LIMIT", 0)

    first = _paid_order(auth_client)
    assert auth_client.post(f"/api/payment/orders/{first['id']}/refund", json={}).status_code == 200

    second = _paid_order(auth_client)
    r = auth_client.post(f"/api/payment/orders/{second['id']}/refund", json={})
    assert r.status_code == 429, r.text
    assert populated_db["db"].get_payment_order(second["id"])["status"] == "PAID"


def test_refund_monthly_limit(auth_client, populated_db, monkeypatch):
    """退款防刷：当月退款申请超过上限返回 429"""
    monkeypatch.setattr(config, "PAYMENT_REFUND_DAILY_LIMIT", 0)
    monkeypatch.setattr(config, "PAYMENT_REFUND_MONTHLY_LIMIT", 1)

    first = _paid_order(auth_client)
    assert auth_client.post(f"/api/payment/orders/{first['id']}/refund", json={}).status_code == 200

    second = _paid_order(auth_client)
    r = auth_client.post(f"/api/payment/orders/{second['id']}/refund", json={})
    assert r.status_code == 429, r.text
    assert populated_db["db"].get_payment_order(second["id"])["status"] == "PAID"


def test_refund_retry_skips_quota_check(auth_client, monkeypatch):
    """处理中的退款单重试属幂等复用，不占用新的退款次数额度"""
    monkeypatch.setattr(config, "PAYMENT_REFUND_DAILY_LIMIT", 1)
    monkeypatch.setattr(config, "PAYMENT_REFUND_MONTHLY_LIMIT", 0)

    order = _paid_order(auth_client)

    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_svc, "is_configured", lambda: True)
    monkeypatch.setattr(
        pay_svc, "refund_order",
        lambda *a, **k: {"status": "PROCESSING", "refund_id": "WX-REFUND-1"},
    )

    r1 = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={})
    assert r1.status_code == 200, r1.text
    assert r1.json()["refund"]["status"] == "PROCESSING"

    r2 = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={})
    assert r2.status_code == 200, r2.text
    assert r2.json()["refund"]["id"] == r1.json()["refund"]["id"]


def test_notify_public_key_mode_marks_order_paid(auth_client, populated_db,
                                                 monkeypatch, tmp_path):
    """公钥模式回调端到端：Wechatpay-Serial=PUB_KEY_ID_xxx 验签通过并把订单置为已支付"""
    import base64
    import time
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_path = tmp_path / "wechatpay_public_key.pem"
    pub_path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    api_v3_key = "0123456789abcdef0123456789abcdef"
    monkeypatch.setattr(config, "WECHAT_PAY_PUBLIC_KEY_PATH", str(pub_path))
    monkeypatch.setattr(config, "WECHAT_PAY_PUBLIC_KEY_ID", "PUB_KEY_ID_TEST")
    # payment 模块在导入时直接绑定了配置常量，需同时打补丁
    monkeypatch.setattr(pay_svc, "WECHAT_PAY_PUBLIC_KEY_PATH", str(pub_path))
    monkeypatch.setattr(pay_svc, "WECHAT_PAY_PUBLIC_KEY_ID", "PUB_KEY_ID_TEST")
    monkeypatch.setattr(pay_svc, "_public_key", None)
    monkeypatch.setattr(pay_svc, "WECHAT_PAY_API_V3_KEY", api_v3_key)

    # 先在 MOCK 模式建单，避免测试触发真实微信下单请求
    order = auth_client.post("/api/payment/create-order", json={"plan": "pro"}).json()["order"]

    # 回调阶段切换为真实验签路径
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_svc, "is_configured", lambda: True)

    nonce12 = "a" * 12
    aad = "transaction"
    plaintext = json.dumps({
        "out_trade_no": order["out_trade_no"],
        "trade_state": "SUCCESS",
        "transaction_id": "TX-PUBKEY-1",
    }).encode("utf-8")
    ciphertext = base64.b64encode(
        AESGCM(api_v3_key.encode()).encrypt(nonce12.encode(), plaintext, aad.encode())
    ).decode("utf-8")
    payload = {
        "id": "EV-PK-1",
        "event_type": "TRANSACTION.SUCCESS",
        "resource_type": "encrypt-resource",
        "resource": {
            "algorithm": "AEAD_AES_256_GCM",
            "nonce": nonce12,
            "associated_data": aad,
            "ciphertext": ciphertext,
        },
    }
    raw_body = json.dumps(payload)
    timestamp = str(int(time.time()))
    nonce = "notify-nonce"
    message = f"{timestamp}\n{nonce}\n{raw_body}\n".encode("utf-8")
    signature = base64.b64encode(
        key.sign(message, padding.PKCS1v15(), hashes.SHA256())
    ).decode("utf-8")

    resp = auth_client.post(
        "/api/payment/notify",
        content=raw_body,
        headers={
            "Wechatpay-Serial": "PUB_KEY_ID_TEST",
            "Wechatpay-Signature": signature,
            "Wechatpay-Timestamp": timestamp,
            "Wechatpay-Nonce": nonce,
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 200, resp.text
    assert populated_db["db"].get_payment_order(order["id"])["status"] == "PAID"


def test_late_pay_notify_does_not_revive_refunded_order(auth_client, populated_db):
    """支付回调晚到（订单已退款）时不得改回 PAID、不得恢复会员：微信回调会重试"""
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"

    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    assert db.get_payment_order(order["id"])["status"] == "REFUNDED"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_reconcile_membership_repairs_stale_paid_order(auth_client, populated_db):
    """历史漂移修复：退款单已成功但订单仍是 PAID（回调漏处理）时，对账撤销该单会员"""
    from backend.routes.payment import reconcile_membership
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})

    # 人为制造漂移：订单改回 PAID、会员改回 pro（模拟退款漏处理后被支付回调覆盖）
    with db.get_connection() as conn:
        conn.execute("UPDATE orders SET status = 'PAID' WHERE id = ?", (order["id"],))
        conn.execute(
            "UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?",
            ("2099-01-01T00:00:00+08:00", populated_db["user_id"]),
        )
        conn.commit()
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"

    assert reconcile_membership() == 1
    assert db.get_payment_order(order["id"])["status"] == "REFUNDED"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_reconcile_membership_ignores_healthy_orders(auth_client, populated_db):
    """对账只修漂移：正常已支付订单不受影响"""
    from backend.routes.payment import reconcile_membership
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")

    assert reconcile_membership() == 0
    assert db.get_payment_order(order["id"])["status"] == "PAID"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"


def test_refund_request_channel_failure_marks_closed(auth_client, populated_db, monkeypatch):
    """渠道拒绝退款请求：退款单置 CLOSED，不留 PROCESSING 幽灵单，订单与会员都不动"""
    from src.services import payment as pay_mod
    db = populated_db["db"]
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")

    def _raise(*_a, **_k):
        raise RuntimeError('微信支付接口调用失败 400: {"code":"PARAM_ERROR","message":"参数错误"}')

    monkeypatch.setattr(pay_mod, "refund_order", _raise)
    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 502

    refunds = db.list_refunds_by_order(order["id"])
    assert [x["status"] for x in refunds] == ["CLOSED"]
    assert db.get_payment_order(order["id"])["status"] == "PAID"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"

    # 渠道恢复后重试：不复用失败单，重新发起并正常撤销会员
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})
    r2 = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "重试"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["refund"]["status"] == "PROCESSING"
    assert r2.json()["refund"]["id"] != refunds[0]["id"]
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_refund_request_closed_status_keeps_membership(auth_client, populated_db, monkeypatch):
    """渠道直接返回未受理终态（CLOSED）：钱没退，会员不能被撤销"""
    from src.services import payment as pay_mod
    db = populated_db["db"]
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "CLOSED", "refund_id": "R1"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")

    r = auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    assert r.status_code == 200, r.text
    assert r.json()["refund"]["status"] == "CLOSED"
    assert r.json()["order"]["status"] == "PAID"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"


def test_refund_query_channel_not_found_closes_refund(auth_client, populated_db, monkeypatch):
    """渠道查单回「退款单不存在」：按未受理收尾（CLOSED + 还回会员），接口不再 500"""
    from src.services import payment as pay_mod
    db = populated_db["db"]
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    refund = auth_client.post(f"/api/payment/orders/{order['id']}/refund",
                              json={"reason": "test"}).json()["refund"]
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"

    def _not_found(*_a, **_k):
        raise RuntimeError(
            '微信支付接口调用失败 404: {"code":"RESOURCE_NOT_EXISTS","message":"退款单不存在"}'
        )

    monkeypatch.setattr(pay_mod, "query_refund", _not_found)
    r = auth_client.post(f"/api/payment/orders/{order['id']}/refunds/{refund['id']}/query")
    assert r.status_code == 200, r.text
    assert r.json()["refund"]["status"] == "CLOSED"
    assert r.json()["wechat"]["unaccepted"] is True
    assert db.get_payment_order(order["id"])["status"] == "PAID"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"


def test_reconcile_survives_channel_error_and_repairs_membership(
        auth_client, populated_db, monkeypatch):
    """一笔退款单查单失败不能拖垮对账循环：会员状态漂移仍要被修复"""
    from backend.routes.payment import reconcile_pending_refunds, reconcile_membership
    from src.services import payment as pay_mod
    db = populated_db["db"]
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", False)
    monkeypatch.setattr(pay_mod, "is_configured", lambda: True)
    monkeypatch.setattr(pay_mod, "native_create_order",
                        lambda *a, **k: {"code_url": "weixin://wxpay/bizpayurl?pr=REAL"})
    monkeypatch.setattr(pay_mod, "refund_order",
                        lambda *a, **k: {"status": "PROCESSING", "refund_id": "R1"})

    # 订单 A：退款已受理，但渠道查单持续报错
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order_a = resp.json()["order"]
    db.mark_payment_order_paid(order_a["out_trade_no"], "T1", "")

    def _boom(*_a, **_k):
        raise RuntimeError("渠道网络超时")

    monkeypatch.setattr(pay_mod, "query_refund", _boom)
    refund_a = auth_client.post(f"/api/payment/orders/{order_a['id']}/refund",
                                json={"reason": "test"}).json()["refund"]

    # 订单 B：历史漂移（退款单已成功，订单却还是 PAID）
    order_b = db.create_payment_order(populated_db["user_id"], "WXDRIFT001", "Pro 版", 1990,
                                      "pro", period="monthly", months=1)
    db.mark_payment_order_paid(order_b["out_trade_no"], "T2", "")
    refund_b = db.create_refund(order_b["id"], populated_db["user_id"], "RFDRIFT001", 1990, "")
    db.update_refund(refund_b["id"], status="SUCCESS")

    assert reconcile_pending_refunds() == 0  # 查单失败只跳过该笔，不抛异常
    assert db.get_refund(refund_a["id"])["status"] == "PROCESSING"
    assert reconcile_membership() == 1  # 后续的会员状态对账照常执行
    assert db.get_payment_order(order_b["id"])["status"] == "REFUNDED"


def test_legacy_order_counts_as_plan_period_not_permanent(auth_client, populated_db):
    """设计月费/年费之前的存量订单（months=0、无 period）按套餐周期计，不再是终身会员"""
    from src.services.payment import add_months
    db = populated_db["db"]
    legacy = db.create_payment_order(populated_db["user_id"], "WXLEGACY010", "Pro 版", 1990, "pro")
    db.mark_payment_order_paid(legacy["out_trade_no"], "T0", "")

    stored = db.get_payment_order(legacy["id"])
    user = db.get_user_by_id(populated_db["user_id"])
    assert user["plan_expires_at"] != ""  # 不再是「永久有效」
    assert user["plan_expires_at"] == add_months(stored["paid_at"], 1)  # 月费价 → 1 个月


def test_refund_after_legacy_order_falls_back_to_free(auth_client, populated_db):
    """存量一次性订单 + 新购月费：退款后应回落 free，而不是 pro +「永久有效」"""
    from datetime import datetime, timedelta
    db = populated_db["db"]
    legacy = db.create_payment_order(populated_db["user_id"], "WXLEGACY011", "Pro 版", 1990, "pro")
    db.mark_payment_order_paid(legacy["out_trade_no"], "T0", "")
    # 存量订单是 40 天前付的：它那一个月早已用完
    past = (datetime.now() - timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    with db.get_connection() as conn:
        conn.execute("UPDATE orders SET paid_at = ? WHERE id = ?", (past, legacy["id"]))
        conn.commit()
    db.recompute_user_membership(populated_db["user_id"])
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"

    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"

    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    me = auth_client.get("/api/auth/me").json()["user"]
    assert me["plan"] == "free"
    assert me["plan_expires_at"] != ""  # 显示已过期日期，而不是「永久有效」
