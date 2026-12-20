# -*- coding: utf-8 -*-
"""Regression tests: paid plan must be visible without re-login.

Payment success upgrades the plan in the database. The frontend used to render
the plan from a stale localStorage snapshot, so users had to log out and back
in before seeing free -> pro.
"""
import pytest
from datetime import datetime, timedelta

from src import config


@pytest.fixture(autouse=True)
def _enable_alipay_mock(monkeypatch):
    monkeypatch.setattr(config, "ALIPAY_ENABLED", True)
    monkeypatch.setattr(config, "ALIPAY_MOCK", True)


def _pay_pro_order(client):
    resp = client.post(
        "/api/payment/create-order",
        json={"plan": "pro", "period": "yearly", "channel": "alipay"},
    )
    assert resp.status_code == 200, resp.text
    order = resp.json()["order"]
    paid = client.post("/api/payment/orders/%s/mock-pay" % order["id"])
    assert paid.status_code == 200, paid.text
    return order


def test_me_reflects_paid_plan_without_relogin(auth_client, populated_db):
    _pay_pro_order(auth_client)
    me = auth_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["plan"] == "pro"


def test_login_response_reflects_paid_plan(auth_client, populated_db):
    _pay_pro_order(auth_client)
    auth_client.headers.pop("Authorization", None)
    resp = auth_client.post(
        "/api/auth/login",
        json={"username": "testuser", "password": "TestPass123!"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["plan"] == "pro"


def test_me_reports_free_for_expired_plan(auth_client, populated_db):
    db = populated_db["db"]
    past = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?",
            (past, populated_db["user_id"]),
        )
        conn.commit()
    me = auth_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["plan"] == "free"


def test_me_plan_matches_usage_plan(auth_client, populated_db):
    _pay_pro_order(auth_client)
    me = auth_client.get("/api/auth/me")
    usage = auth_client.get("/api/auth/usage")
    assert me.json()["user"]["plan"] == "pro"
    assert usage.json()["plan"] == "pro"
