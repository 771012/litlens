# -*- coding: utf-8 -*-
"""会员状态修复工具测试：退款后仍显示 pro 的漂移诊断与修复"""
import sys

import pytest

from src import config


@pytest.fixture(autouse=True)
def _enable_mock(monkeypatch):
    monkeypatch.setattr(config, "WECHAT_PAY_MOCK", True)


def _make_drift(auth_client, populated_db):
    """造出「退款单已成功、订单却仍是 PAID、用户仍是 pro」的漂移现场"""
    db = populated_db["db"]
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    db.mark_payment_order_paid(order["out_trade_no"], "T1", "")
    auth_client.post(f"/api/payment/orders/{order['id']}/refund", json={"reason": "test"})
    with db.get_connection() as conn:
        conn.execute("UPDATE orders SET status = 'PAID' WHERE id = ?", (order["id"],))
        conn.execute(
            "UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?",
            ("2099-01-01T00:00:00+08:00", populated_db["user_id"]),
        )
        conn.commit()
    return order


def test_doctor_detects_drift_without_writing(auth_client, populated_db, monkeypatch, capsys):
    """默认只读：能报出漂移，但不改数据库"""
    from scripts import membership_doctor
    order = _make_drift(auth_client, populated_db)
    monkeypatch.setattr(sys, "argv", ["membership_doctor.py", "--email", "test@example.com"])

    assert membership_doctor.main() == 0
    assert "漂移" in capsys.readouterr().out
    assert populated_db["db"].get_payment_order(order["id"])["status"] == "PAID"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"


def test_doctor_fix_revokes_membership(auth_client, populated_db, monkeypatch, capsys):
    """--fix：订单置为已退款，用户回落免费版"""
    from scripts import membership_doctor
    order = _make_drift(auth_client, populated_db)
    monkeypatch.setattr(
        sys, "argv", ["membership_doctor.py", "--email", "test@example.com", "--fix"]
    )

    assert membership_doctor.main() == 0
    assert populated_db["db"].get_payment_order(order["id"])["status"] == "REFUNDED"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"


def test_doctor_all_skips_healthy_users(auth_client, populated_db, monkeypatch, capsys):
    """--all：健康用户不产生漂移告警"""
    from scripts import membership_doctor
    resp = auth_client.post("/api/payment/create-order",
                            json={"plan": "pro", "period": "monthly", "channel": "wechat"})
    order = resp.json()["order"]
    populated_db["db"].mark_payment_order_paid(order["out_trade_no"], "T1", "")
    monkeypatch.setattr(sys, "argv", ["membership_doctor.py", "--all"])

    assert membership_doctor.main() == 0
    out = capsys.readouterr().out
    assert "发现漂移 0 个" in out
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "pro"


def test_doctor_explains_legacy_order(auth_client, populated_db, monkeypatch, capsys):
    """存量一次性订单按套餐周期计：doctor 要说明来源，并提示 --revoke-legacy"""
    from scripts import membership_doctor
    db = populated_db["db"]
    legacy = db.create_payment_order(populated_db["user_id"], "WXLEGACY001", "Pro 版", 1990, "pro")
    db.mark_payment_order_paid(legacy["out_trade_no"], "T1", "")
    monkeypatch.setattr(sys, "argv", ["membership_doctor.py", "--email", "test@example.com"])

    assert membership_doctor.main() == 0
    out = capsys.readouterr().out
    assert "设计月费/年费之前的存量订单" in out
    assert "--revoke-legacy" in out


def test_doctor_revoke_legacy_clears_membership(auth_client, populated_db, monkeypatch, capsys):
    """--revoke-legacy：作废存量一次性订单后账号回落免费版"""
    from scripts import membership_doctor
    db = populated_db["db"]
    legacy = db.create_payment_order(populated_db["user_id"], "WXLEGACY002", "Pro 版", 1990, "pro")
    db.mark_payment_order_paid(legacy["out_trade_no"], "T1", "")
    monkeypatch.setattr(sys, "argv", [
        "membership_doctor.py", "--email", "test@example.com", "--revoke-legacy"])

    assert membership_doctor.main() == 0
    assert db.get_payment_order(legacy["id"])["status"] == "REFUNDED"
    assert auth_client.get("/api/auth/me").json()["user"]["plan"] == "free"
