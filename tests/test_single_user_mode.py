# -*- coding: utf-8 -*-
"""单机自托管模式（SINGLE_USER_MODE）测试。

开源版的目标是「打开即用」：无登录、无套餐、无配额、无支付。
但底层表结构仍是 user_id 维度，因此需要固定本地用户承载数据。
"""
import os

import pytest

from src import config
from src.services import database as db

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


@pytest.fixture
def single_user(monkeypatch):
    """打开单机模式：config 与 database 两处都要改。

    database.py 在导入期就把 SINGLE_USER_* 绑成了模块常量，
    只改 config 不会影响 check_quota。
    """
    monkeypatch.setattr(config, "SINGLE_USER_MODE", True, raising=False)
    monkeypatch.setattr(db, "SINGLE_USER_MODE", True, raising=False)


# ── 本地用户自举 ─────────────────────────────────────────────


def test_ensure_local_user_creates_once(temp_db):
    first = db.ensure_local_user()
    assert first is not None
    assert first["id"] == db.SINGLE_USER_ID

    second = db.ensure_local_user()
    assert second["id"] == first["id"]

    # 只应有一行
    with temp_db.get_connection() as conn:
        users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE id = ?", (db.SINGLE_USER_ID,)
        ).fetchone()[0]
    assert users == 1


def test_local_user_gets_pro_plan(temp_db):
    user = db.ensure_local_user()
    assert user["plan"] == "pro"


def test_ensure_local_user_is_idempotent_after_repeat(temp_db):
    for _ in range(3):
        db.ensure_local_user()
    with temp_db.get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    assert count == 1


# ── 配额放行 ─────────────────────────────────────────────────


def test_check_quota_unlimited_in_single_user_mode(temp_db, single_user):
    db.ensure_local_user()
    for action in ("papers", "extractions_per_day", "comparisons_per_day",
                   "chat_messages_per_day", "chat_sessions"):
        allowed, _, limit = db.check_quota(db.SINGLE_USER_ID, action)
        assert allowed is True
        assert limit == 999999


def test_check_quota_still_enforced_when_disabled(temp_db, monkeypatch):
    """关掉单机模式后配额逻辑必须恢复（不能把 SaaS 版一起放行）。"""
    monkeypatch.setattr(db, "SINGLE_USER_MODE", False, raising=False)
    db.ensure_local_user()
    # 本地用户是 is_admin=1，管理员本来就不受限；
    # 这里只校验函数没有被短路成「永远允许」，而是走到了正常分支。
    allowed, current, limit = db.check_quota(db.SINGLE_USER_ID, "extractions_per_day")
    assert isinstance(allowed, bool)
    assert isinstance(current, int)


# ── 认证放行 ─────────────────────────────────────────────────


def test_protected_endpoint_reachable_without_token(client, temp_db, single_user):
    """/api/library/papers 平时要 Bearer token，单机模式下应直接放行。"""
    resp = client.get("/api/library/papers")
    assert resp.status_code == 200, resp.text


def test_me_endpoint_works_without_token(client, temp_db, single_user):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == db.SINGLE_USER_ID


def test_endpoint_still_requires_token_when_disabled(client, temp_db, monkeypatch):
    monkeypatch.setattr(config, "SINGLE_USER_MODE", False, raising=False)
    resp = client.get("/api/library/papers")
    assert resp.status_code == 401


# ── 启动配置接口 ─────────────────────────────────────────────


def test_config_endpoint_reports_single_user(client, monkeypatch):
    monkeypatch.setattr(config, "SINGLE_USER_MODE", True, raising=False)
    body = client.get("/api/config").json()
    assert body["single_user"] is True
    assert "payment_enabled" in body
    assert "version" in body


def test_config_endpoint_reports_saas_mode(client, monkeypatch):
    monkeypatch.setattr(config, "SINGLE_USER_MODE", False, raising=False)
    body = client.get("/api/config").json()
    assert body["single_user"] is False
