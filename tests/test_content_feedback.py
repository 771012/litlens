# -*- coding: utf-8 -*-
"""生成内容点赞/踩反馈 测试（DB + API + 管理端）"""
import os
import pytest

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


# ═══════════════════════════════════════════════════════════════
# DB 层
# ═══════════════════════════════════════════════════════════════

class TestContentFeedbackDB:
    def test_save_and_get(self, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        record = db.save_content_feedback(user_id, "comparison", "c1", "up")
        assert record is not None
        assert record["reaction"] == "up"
        assert record["module"] == "comparison"
        assert record["target_id"] == "c1"
        got = db.get_content_feedback(user_id, "comparison", "c1")
        assert got["reaction"] == "up"

    def test_upsert_updates(self, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.save_content_feedback(user_id, "chat", "m1", "up", "很好")
        db.save_content_feedback(user_id, "chat", "m1", "down", "不够好")
        got = db.get_content_feedback(user_id, "chat", "m1")
        assert got["reaction"] == "down"
        assert got["feedback_text"] == "不够好"
        with db.get_connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM content_feedback WHERE user_id = ? AND target_id = ?",
                (user_id, "m1"),
            ).fetchone()[0]
        assert count == 1

    def test_invalid_module_rejected(self, populated_db):
        db = populated_db["db"]
        assert db.save_content_feedback("u", "unknown", "t", "up") is None

    def test_invalid_reaction_rejected(self, populated_db):
        db = populated_db["db"]
        assert db.save_content_feedback("u", "chat", "t", "maybe") is None

    def test_delete(self, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.save_content_feedback(user_id, "extraction", "p1", "up")
        assert db.delete_content_feedback(user_id, "extraction", "p1") is True
        assert db.get_content_feedback(user_id, "extraction", "p1") is None
        assert db.delete_content_feedback(user_id, "extraction", "p1") is False

    def test_stats(self, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.save_content_feedback(user_id, "comparison", "c1", "up")
        db.save_content_feedback(user_id, "comparison", "c2", "down")
        db.save_content_feedback(user_id, "chat", "m1", "up")
        stats = db.get_content_feedback_stats()
        assert stats["total"] == 3
        assert stats["up"] == 2
        assert stats["down"] == 1
        assert stats["by_module"]["comparison"]["total"] == 2
        assert stats["by_module"]["chat"]["up"] == 1

    def test_list_filters(self, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.save_content_feedback(user_id, "comparison", "c1", "up", "报告很清晰")
        db.save_content_feedback(user_id, "chat", "m1", "down", "回答偏了")
        items = db.list_content_feedback()
        assert len(items) == 2
        items = db.list_content_feedback(module="chat")
        assert len(items) == 1
        assert items[0]["target_id"] == "m1"
        items = db.list_content_feedback(reaction="up")
        assert len(items) == 1
        items = db.list_content_feedback(keyword="清晰")
        assert len(items) == 1
        assert items[0]["username"] == "testuser"


class TestChatMessageId:
    def test_save_chat_message_returns_id(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1")
        message_id = temp_db.save_chat_message("s1", "assistant", "Hello")
        assert isinstance(message_id, int) and message_id > 0
        history = temp_db.get_chat_history("s1")
        assert len(history) == 1
        assert history[0]["id"] == message_id


# ═══════════════════════════════════════════════════════════════
# API 层
# ═══════════════════════════════════════════════════════════════

class TestContentFeedbackAPI:
    def test_submit_requires_auth(self, client):
        resp = client.post("/api/content-feedback", json={
            "module": "comparison", "target_id": "c1", "reaction": "up",
        })
        assert resp.status_code == 401

    def test_get_requires_auth(self, client):
        resp = client.get("/api/content-feedback", params={
            "module": "comparison", "target_id": "c1",
        })
        assert resp.status_code == 401

    def test_submit_and_get(self, auth_client):
        resp = auth_client.post("/api/content-feedback", json={
            "module": "comparison", "target_id": "c1", "reaction": "up",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["feedback"]["reaction"] == "up"

        resp = auth_client.get("/api/content-feedback", params={
            "module": "comparison", "target_id": "c1",
        })
        assert resp.status_code == 200
        assert resp.json()["feedback"]["reaction"] == "up"

    def test_submit_update_reaction(self, auth_client):
        auth_client.post("/api/content-feedback", json={
            "module": "chat", "target_id": "m1", "reaction": "up",
        })
        resp = auth_client.post("/api/content-feedback", json={
            "module": "chat", "target_id": "m1", "reaction": "down", "feedback_text": "不对",
        })
        assert resp.status_code == 200
        assert resp.json()["feedback"]["reaction"] == "down"
        assert resp.json()["feedback"]["feedback_text"] == "不对"

    def test_submit_invalid_module(self, auth_client):
        resp = auth_client.post("/api/content-feedback", json={
            "module": "unknown", "target_id": "x", "reaction": "up",
        })
        assert resp.status_code == 400

    def test_submit_invalid_reaction(self, auth_client):
        resp = auth_client.post("/api/content-feedback", json={
            "module": "chat", "target_id": "x", "reaction": "maybe",
        })
        assert resp.status_code == 400

    def test_delete(self, auth_client):
        auth_client.post("/api/content-feedback", json={
            "module": "extraction", "target_id": "p1", "reaction": "up",
        })
        resp = auth_client.delete("/api/content-feedback", params={
            "module": "extraction", "target_id": "p1",
        })
        assert resp.status_code == 200
        resp = auth_client.get("/api/content-feedback", params={
            "module": "extraction", "target_id": "p1",
        })
        assert resp.json()["feedback"] is None


class TestContentFeedbackAdmin:
    def test_admin_list_requires_key(self, auth_client):
        # 不带 X-Admin-Key
        resp = auth_client.get("/api/admin/content-feedback")
        assert resp.status_code == 403

    def test_admin_list(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.save_content_feedback(user_id, "comparison", "c1", "up", "不错")
        resp = admin_client.get("/api/admin/content-feedback")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["feedback"][0]["username"] == "testuser"

    def test_admin_stats(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.save_content_feedback(user_id, "chat", "m1", "down")
        resp = admin_client.get("/api/admin/content-feedback/stats")
        assert resp.status_code == 200
        stats = resp.json()
        assert stats["total"] == 1
        assert stats["down"] == 1
