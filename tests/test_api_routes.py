# -*- coding: utf-8 -*-
"""抽取 + 对比 + 对话 + 反馈 + 评测 API 路由测试"""
import os
import json
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


# ═══════════════════════════════════════════════════════════════
# 抽取 API 测试
# ═══════════════════════════════════════════════════════════════

class TestExtractionAPI:
    """抽取 API 测试"""

    def test_get_extraction_not_extracted(self, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = auth_client.get(f"/api/extraction/{paper_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["extracted"] is False

    def test_get_extraction_with_result(self, auth_client, populated_db, sample_extraction):
        db = populated_db["db"]
        paper_id = populated_db["paper_id"]
        db.save_extraction(paper_id, "ext-1", sample_extraction)

        response = auth_client.get(f"/api/extraction/{paper_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["extracted"] is True
        assert "基础信息" in data["data"]

    def test_get_extraction_nonexistent_paper(self, auth_client):
        response = auth_client.get("/api/extraction/nonexistent")
        assert response.status_code == 404

    def test_get_extraction_other_user(self, auth_client, populated_db, temp_db):
        temp_db.create_user("other", "other", "other@test.com", "hash")
        temp_db.add_paper("op", "other", "Other", "o.pdf", "/tmp/o.pdf")
        response = auth_client.get("/api/extraction/op")
        assert response.status_code == 403

    @patch("backend.routes.extraction.run_structured_extraction")
    def test_run_extraction_success(self, mock_extract, auth_client, populated_db):
        mock_extract.return_value = {
            "extraction_result": {"基础信息": {"title": "Extracted"}},
            "extraction_error": False,
            "known_fields": {},
        }
        paper_id = populated_db["paper_id"]
        response = auth_client.post(f"/api/extraction/{paper_id}/extract")
        assert response.status_code == 200
        assert response.json()["extracted"] is True

    @patch("backend.routes.extraction.run_structured_extraction")
    def test_run_extraction_failure(self, mock_extract, auth_client, populated_db):
        mock_extract.side_effect = Exception("LLM error")
        paper_id = populated_db["paper_id"]
        response = auth_client.post(f"/api/extraction/{paper_id}/extract")
        assert response.status_code == 500

    def test_run_extraction_unauthorized(self, client, populated_db):
        paper_id = populated_db["paper_id"]
        response = client.post(f"/api/extraction/{paper_id}/extract")
        assert response.status_code == 401
    def test_put_extraction_edit_saves(self, auth_client, populated_db, sample_extraction):
        db = populated_db["db"]
        paper_id = populated_db["paper_id"]
        db.save_extraction(paper_id, "ext-1", sample_extraction)
        resp = auth_client.put(f"/api/extraction/{paper_id}", json={"data": {"基础信息": {"title": "Edited Title"}}})
        assert resp.status_code == 200
        assert resp.json()["saved"] is True
        assert db.get_extraction_edit(paper_id)["基础信息"]["title"] == "Edited Title"

    def test_get_extraction_returns_edits(self, auth_client, populated_db, sample_extraction):
        db = populated_db["db"]
        paper_id = populated_db["paper_id"]
        db.save_extraction(paper_id, "ext-1", sample_extraction)
        db.save_extraction_edit(paper_id, {"基础信息": {"title": "Edited"}})
        resp = auth_client.get(f"/api/extraction/{paper_id}")
        assert resp.status_code == 200
        assert resp.json()["edits"]["基础信息"]["title"] == "Edited"

    def test_delete_extraction_edit_clears(self, auth_client, populated_db, sample_extraction):
        db = populated_db["db"]
        paper_id = populated_db["paper_id"]
        db.save_extraction(paper_id, "ext-1", sample_extraction)
        db.save_extraction_edit(paper_id, {"基础信息": {}})
        resp = auth_client.delete(f"/api/extraction/{paper_id}")
        assert resp.status_code == 200
        assert db.get_extraction_edit(paper_id) is None

    def test_put_extraction_edit_requires_result(self, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        resp = auth_client.put(f"/api/extraction/{paper_id}", json={"data": {}})
        assert resp.status_code == 400


# ═══════════════════════════════════════════════════════════════
# 对比 API 测试
# ═══════════════════════════════════════════════════════════════

class TestComparisonAPI:
    """对比 API 测试"""

    def test_compare_missing_papers(self, auth_client):
        response = auth_client.post("/api/comparison/compare", json={
            "paper_ids": ["p1", "p2"],
        })
        assert response.status_code == 404

    def test_compare_too_few_papers(self, auth_client):
        response = auth_client.post("/api/comparison/compare", json={
            "paper_ids": ["p1"],
        })
        assert response.status_code == 422

    @patch("backend.routes.comparison.get_or_create_collection")
    def test_compare_requires_vector_data(self, mock_col, auth_client, populated_db, sample_extraction, sample_extraction_2):
        db = populated_db["db"]
        user_id = populated_db["user_id"]

        p2_id = "paper-002"
        db.add_paper(p2_id, user_id, "Paper 2", "p2.pdf", "/tmp/p2.pdf")
        db.save_extraction(populated_db["paper_id"], "e1", sample_extraction)
        db.save_extraction(p2_id, "e2", sample_extraction_2)

        mock_col.return_value.get.return_value = {"ids": []}
        response = auth_client.post("/api/comparison/compare", json={
            "paper_ids": [populated_db["paper_id"], p2_id],
        })
        assert response.status_code == 400

    @patch("backend.routes.comparison.compare_papers")
    @patch("backend.routes.comparison.get_or_create_collection")
    def test_compare_full_mode(self, mock_col, mock_compare, auth_client, populated_db, sample_extraction, sample_extraction_2):
        db = populated_db["db"]
        user_id = populated_db["user_id"]

        p2_id = "paper-002"
        db.add_paper(p2_id, user_id, "Paper 2", "p2.pdf", "/tmp/p2.pdf")
        db.save_extraction(populated_db["paper_id"], "e1", sample_extraction)
        db.save_extraction(p2_id, "e2", sample_extraction_2)

        mock_col.return_value.get.return_value = {"ids": ["x"]}
        mock_compare.return_value = {"report": "# 对比报告", "citations": {}}
        response = auth_client.post("/api/comparison/compare", json={
            "paper_ids": [populated_db["paper_id"], p2_id],
        })
        assert response.status_code == 200
        assert response.json()["report"] is not None


# ═══════════════════════════════════════════════════════════════
# 对话 API 测试
# ═══════════════════════════════════════════════════════════════

class TestChatAPI:
    """对话 API 测试"""

    def test_create_session(self, auth_client):
        response = auth_client.post("/api/chat/sessions/new")
        assert response.status_code == 200
        assert "session_id" in response.json()

    def test_create_session_prunes_over_limit(self, auth_client):
        first = auth_client.post("/api/chat/sessions/new").json()["session_id"]
        for _ in range(10):
            response = auth_client.post("/api/chat/sessions/new")
            assert response.status_code == 200
        sessions = auth_client.get("/api/chat/sessions").json()["sessions"]
        ids = {s["id"] for s in sessions}
        assert len(ids) == 3
        assert first not in ids

    def test_list_sessions(self, auth_client):
        auth_client.post("/api/chat/sessions/new")
        response = auth_client.get("/api/chat/sessions")
        assert response.status_code == 200
        assert "sessions" in response.json()

    def test_get_session_history(self, auth_client):
        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]
        response = auth_client.get(f"/api/chat/sessions/{sid}")
        assert response.status_code == 200
        assert "messages" in response.json()

    def test_toggle_favorite(self, auth_client):
        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]
        response = auth_client.patch(f"/api/chat/sessions/{sid}/favorite")
        assert response.status_code == 200
        assert "is_favorite" in response.json()

    def test_rename_session(self, auth_client):
        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]
        response = auth_client.patch(f"/api/chat/sessions/{sid}/rename", json={
            "title": "Renamed Session",
        })
        assert response.status_code == 200

    def test_delete_session(self, auth_client):
        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]
        response = auth_client.delete(f"/api/chat/sessions/{sid}")
        assert response.status_code == 200

    def test_delete_nonexistent_session(self, auth_client):
        response = auth_client.delete("/api/chat/sessions/nonexistent")
        assert response.status_code == 404

    def test_get_session_history_cross_user_forbidden(self, auth_client, populated_db):
        db = populated_db["db"]
        db.create_user("other-user", "other", "other@test.com", "hash")
        db.create_chat_session("other-session", "other-user")
        db.save_chat_message("other-session", "user", "Secret")
        response = auth_client.get("/api/chat/sessions/other-session")
        assert response.status_code == 403

    def test_toggle_favorite_cross_user_forbidden(self, auth_client, populated_db):
        db = populated_db["db"]
        db.create_user("other-user", "other", "other@test.com", "hash")
        db.create_chat_session("other-session", "other-user")
        response = auth_client.patch("/api/chat/sessions/other-session/favorite")
        assert response.status_code == 403

    def test_rename_cross_user_forbidden(self, auth_client, populated_db):
        db = populated_db["db"]
        db.create_user("other-user", "other", "other@test.com", "hash")
        db.create_chat_session("other-session", "other-user")
        response = auth_client.patch("/api/chat/sessions/other-session/rename", json={"title": "Hacked"})
        assert response.status_code == 403

    def test_delete_cross_user_session_forbidden(self, auth_client, populated_db):
        db = populated_db["db"]
        db.create_user("other-user", "other", "other@test.com", "hash")
        db.create_chat_session("other-session", "other-user")
        response = auth_client.delete("/api/chat/sessions/other-session")
        assert response.status_code == 403

    def test_send_message_cross_user_session_forbidden(self, auth_client, populated_db):
        db = populated_db["db"]
        db.create_user("other-user", "other", "other@test.com", "hash")
        db.create_chat_session("other-session", "other-user")
        response = auth_client.post("/api/chat/send", json={
            "session_id": "other-session",
            "paper_ids": [],
            "message": "Hi",
        })
        assert response.status_code == 403

    @patch("backend.routes.chat.build_chat_messages")
    @patch("backend.routes.chat.chat_completion_stream")
    def test_send_message(self, mock_stream, mock_build, auth_client):
        mock_build.return_value = [{"role": "user", "content": "Hello"}]
        mock_stream.return_value = iter(["Hello", " ", "World"])

        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]

        response = auth_client.post("/api/chat/send", json={
            "session_id": sid,
            "paper_ids": [],
            "message": "Hello",
        })
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")

    @patch("backend.routes.chat.build_chat_messages")
    @patch("backend.routes.chat.chat_completion_stream")
    def test_send_message_over_limit(self, mock_stream, mock_build, auth_client):
        mock_build.return_value = [{"role": "user", "content": "Hello"}]
        mock_stream.return_value = iter(["Hello"])

        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]

        response = auth_client.post("/api/chat/send", json={
            "session_id": sid,
            "paper_ids": ["p1", "p2", "p3", "p4"],
            "message": "Hello",
        })
        assert response.status_code == 400

    @patch("backend.routes.chat.get_paper_by_id")
    @patch("backend.routes.chat.build_chat_messages")
    @patch("backend.routes.chat.chat_completion_stream")
    def test_send_message_dedupe_ids(self, mock_stream, mock_build, mock_paper, auth_client):
        mock_build.return_value = [{"role": "user", "content": "Hello"}]
        mock_stream.return_value = iter(["Hello"])
        mock_paper.return_value = {"user_id": "test-user-001"}

        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]

        response = auth_client.post("/api/chat/send", json={
            "session_id": sid,
            "paper_ids": ["p1", "p1", "p2", "p2"],
            "message": "Hello",
        })
        assert response.status_code == 200
        assert mock_build.call_args.kwargs["paper_ids"] == ["p1", "p2"]

    @patch("backend.routes.chat.get_paper_by_id")
    @patch("backend.routes.chat.build_chat_messages")
    @patch("backend.routes.chat.chat_completion_stream")
    def test_send_message_cross_user_paper_forbidden(self, mock_stream, mock_build, mock_paper, auth_client):
        mock_build.return_value = [{"role": "user", "content": "Hello"}]
        mock_stream.return_value = iter(["Hello"])
        # 论文属于其他用户，必须拒绝
        mock_paper.return_value = {"user_id": "another-user"}
        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]
        response = auth_client.post("/api/chat/send", json={
            "session_id": sid,
            "paper_ids": ["foreign-paper"],
            "message": "Hello",
        })
        assert response.status_code == 403

    @patch("backend.routes.chat.CHAT_MAX_ROUNDS_PER_SESSION", 1)
    @patch("backend.routes.chat.build_chat_messages")
    @patch("backend.routes.chat.chat_completion_stream")
    def test_send_message_prunes_over_round_limit(self, mock_stream, mock_build, auth_client):
        mock_build.return_value = [{"role": "user", "content": "Hello"}]
        mock_stream.side_effect = lambda *args, **kwargs: iter(["Hi"])

        resp = auth_client.post("/api/chat/sessions/new")
        sid = resp.json()["session_id"]

        # 第一轮：2 条消息，未超上限，不应有 notice
        first = auth_client.post("/api/chat/send", json={
            "session_id": sid,
            "paper_ids": [],
            "message": "Q1",
        })
        assert first.status_code == 200
        assert "notice" not in first.text

        # 第二轮：4 条消息，超过 1 轮上限（2 条），删除最早 2 条并返回 notice
        second = auth_client.post("/api/chat/send", json={
            "session_id": sid,
            "paper_ids": [],
            "message": "Q2",
        })
        assert second.status_code == 200
        assert '"type": "notice"' in second.text
        assert '"deleted": 2' in second.text

        history = auth_client.get("/api/chat/sessions/" + sid).json()["messages"]
        assert len(history) == 2
        assert history[0]["content"] == "Q2"
        assert history[1]["content"] == "Hi"

    def test_send_message_unauthorized(self, client):
        response = client.post("/api/chat/send", json={
            "session_id": "s1",
            "message": "Hello",
        })
        assert response.status_code == 401


# ═══════════════════════════════════════════════════════════════
# 反馈 API 测试
# ═══════════════════════════════════════════════════════════════

class TestFeedbackAPI:
    """反馈 API 测试"""

    @patch("backend.routes.feedback.send_feedback_email")
    def test_submit_feedback(self, mock_send, auth_client):
        mock_send.return_value = {"success": True, "message": "已提交"}
        response = auth_client.post("/api/feedback/submit", json={
            "type": "feature",
            "text": "希望支持深色模式",
        })
        assert response.status_code == 200

    @patch("backend.routes.feedback.send_feedback_email")
    def test_submit_bug_report(self, mock_send, auth_client):
        mock_send.return_value = {"success": True, "message": "已提交"}
        response = auth_client.post("/api/feedback/submit", json={
            "type": "bug",
            "text": "上传PDF时崩溃",
        })
        assert response.status_code == 200

    def test_submit_empty_feedback(self, auth_client):
        response = auth_client.post("/api/feedback/submit", json={
            "type": "feature",
            "text": "",
        })
        assert response.status_code == 422


# ═══════════════════════════════════════════════════════════════
# 评测 API 测试
# ═══════════════════════════════════════════════════════════════

class TestEvalAPI:
    """评测 API 测试"""

    def test_list_eval_results_empty(self, auth_client):
        response = auth_client.get("/api/eval/results")
        assert response.status_code == 200
        assert response.json()["results"] == []

    def test_get_eval_summary(self, auth_client):
        response = auth_client.get("/api/eval/summary")
        assert response.status_code == 200
        data = response.json()
        assert "total_evaluations" in data

    @patch("backend.routes.eval.judge_extraction")
    @patch("backend.routes.eval.get_extraction")
    @patch("backend.routes.eval.get_paper_by_id")
    def test_run_eval_extraction(self, mock_paper, mock_get_ext, mock_judge, auth_client, populated_db, sample_extraction):
        db = populated_db["db"]
        paper_id = populated_db["paper_id"]
        db.save_extraction(paper_id, "ext-1", sample_extraction)
        mock_paper.return_value = {"id": paper_id, "title": "Test", "user_id": populated_db["user_id"]}
        mock_get_ext.return_value = sample_extraction
        mock_judge.return_value = {"overall": 4.0, "strengths": "Good", "weaknesses": "None"}

        response = auth_client.post("/api/eval/evaluate", json={
            "target_id": paper_id,
            "eval_type": "extraction",
        })
        assert response.status_code == 200

    def test_run_eval_nonexistent_paper(self, auth_client):
        response = auth_client.post("/api/eval/evaluate", json={
            "target_id": "nonexistent",
            "eval_type": "extraction",
        })
        assert response.status_code in (400, 404, 500)

    def test_run_eval_chat_cross_user_forbidden(self, auth_client, populated_db):
        db = populated_db["db"]
        db.create_user("other-user", "other", "other@test.com", "hash")
        db.create_chat_session("other-session", "other-user")
        db.save_chat_message("other-session", "user", "Hello")
        db.save_chat_message("other-session", "assistant", "World")
        response = auth_client.post("/api/eval/evaluate", json={
            "eval_type": "chat",
            "target_id": "other-session",
        })
        assert response.status_code == 403

    def test_eval_unauthorized(self, client):
        response = client.get("/api/eval/results")
        assert response.status_code == 401
