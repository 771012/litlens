# -*- coding: utf-8 -*-
"""数据库服务测试 - 完整 CRUD 覆盖"""
import os
import json
import pytest
from datetime import datetime

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


class TestDatabaseInit:
    """数据库初始化测试"""

    def test_init_db(self, temp_db):
        assert temp_db.DB_PATH.exists()

    def test_tables_created(self, temp_db):
        with temp_db.get_connection() as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            table_names = {row[0] for row in tables}
            expected = {"users", "user_usage", "papers", "extractions",
                        "chat_sessions", "chat_history", "comparison_history", "eval_results", "plan_requests"}
            assert expected.issubset(table_names)


class TestUserCRUD:
    """用户表 CRUD 测试"""

    def test_create_user(self, temp_db):
        user = temp_db.create_user(
            user_id="u1", username="alice", email="alice@test.com",
            password_hash="hash123", display_name="Alice"
        )
        assert user["username"] == "alice"
        assert user["email"] == "alice@test.com"
        assert user["display_name"] == "Alice"
        assert user["plan"] == "free"

    def test_get_user_by_id(self, temp_db):
        temp_db.create_user("u1", "bob", "bob@test.com", "hash")
        user = temp_db.get_user_by_id("u1")
        assert user is not None
        assert user["username"] == "bob"

    def test_get_user_by_username(self, temp_db):
        temp_db.create_user("u1", "charlie", "c@test.com", "hash")
        user = temp_db.get_user_by_username("charlie")
        assert user is not None
        assert user["email"] == "c@test.com"

    def test_get_user_by_email(self, temp_db):
        temp_db.create_user("u1", "dave", "dave@test.com", "hash")
        user = temp_db.get_user_by_email("dave@test.com")
        assert user is not None
        assert user["username"] == "dave"

    def test_get_nonexistent_user(self, temp_db):
        assert temp_db.get_user_by_id("nonexistent") is None
        assert temp_db.get_user_by_username("nonexistent") is None
        assert temp_db.get_user_by_email("nonexistent@test.com") is None

    def test_update_user_profile(self, temp_db):
        temp_db.create_user("u1", "eve", "eve@test.com", "hash")
        temp_db.update_user_profile("u1", display_name="Eve Updated", avatar="avatar.png")
        user = temp_db.get_user_by_id("u1")
        assert user["display_name"] == "Eve Updated"
        assert user["avatar"] == "avatar.png"

    def test_update_user_password(self, temp_db):
        temp_db.create_user("u1", "frank", "frank@test.com", "old_hash")
        temp_db.update_user_password("u1", "new_hash")
        # get_user_by_id 不返回 password_hash，用 SQL 直接查
        with temp_db.get_connection() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id='u1'").fetchone()
            assert row["password_hash"] == "new_hash"

    def test_duplicate_username_raises(self, temp_db):
        temp_db.create_user("u1", "duplicate", "d1@test.com", "hash")
        with pytest.raises(Exception):
            temp_db.create_user("u2", "duplicate", "d2@test.com", "hash")

    def test_duplicate_email_raises(self, temp_db):
        temp_db.create_user("u1", "user1", "same@test.com", "hash")
        with pytest.raises(Exception):
            temp_db.create_user("u2", "user2", "same@test.com", "hash")


class TestPaperCRUD:
    """论文表 CRUD 测试"""

    def test_add_paper(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper(
            paper_id="p1", user_id="u1", title="Attention Is All You Need",
            filename="attention.pdf", filepath="/tmp/attention.pdf",
            authors="Vaswani et al.", file_size=2048000,
        )
        paper = temp_db.get_paper_by_id("p1")
        assert paper is not None
        assert paper["title"] == "Attention Is All You Need"
        assert paper["authors"] == "Vaswani et al."
        assert paper["user_id"] == "u1"

    def test_add_paper_minimal(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        paper = temp_db.get_paper_by_id("p1")
        assert paper is not None
        assert paper["title"] == "Title"

    def test_get_all_papers(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Paper 1", "p1.pdf", "/tmp/p1.pdf")
        temp_db.add_paper("p2", "u1", "Paper 2", "p2.pdf", "/tmp/p2.pdf")
        temp_db.add_paper("p3", "u1", "Paper 3", "p3.pdf", "/tmp/p3.pdf")
        papers = temp_db.get_all_papers("u1")
        assert len(papers) == 3

    def test_get_all_papers_empty(self, temp_db):
        papers = temp_db.get_all_papers("nonexistent")
        assert papers == []

    def test_delete_paper(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        result = temp_db.delete_paper("p1")
        assert result is True
        assert temp_db.get_paper_by_id("p1") is None

    def test_delete_nonexistent_paper(self, temp_db):
        result = temp_db.delete_paper("nonexistent")
        assert result is False

    def test_update_paper_category(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        temp_db.update_paper_category("p1", "大模型")
        paper = temp_db.get_paper_by_id("p1")
        assert paper["category"] == "大模型"

    def test_update_category_empty_string(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        temp_db.update_paper_category("p1", "大模型")
        temp_db.update_paper_category("p1", "")
        paper = temp_db.get_paper_by_id("p1")
        assert paper["category"] == ""

    def test_get_paper_by_id_nonexistent(self, temp_db):
        assert temp_db.get_paper_by_id("no-such-id") is None


class TestExtraction:
    """抽取结果存储测试"""

    def test_save_and_get_extraction(self, temp_db, sample_extraction):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        temp_db.save_extraction("p1", "ext-1", sample_extraction)
        result = temp_db.get_extraction("p1")
        assert result is not None
        assert result["基础信息"]["title"] == "Test Paper"

    def test_get_extraction_nonexistent(self, temp_db):
        result = temp_db.get_extraction("nonexistent")
        assert result is None

    def test_overwrite_extraction(self, temp_db, sample_extraction):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        temp_db.save_extraction("p1", "ext-1", sample_extraction)
        updated = {"基础信息": {"title": "Updated Title"}}
        temp_db.save_extraction("p1", "ext-2", updated)
        result = temp_db.get_extraction("p1")
        assert result["基础信息"]["title"] == "Updated Title"

    def test_get_extracted_paper_ids_subset(self, temp_db, sample_extraction):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title A", "a.pdf", "/tmp/a.pdf")
        temp_db.add_paper("p2", "u1", "Title B", "b.pdf", "/tmp/b.pdf")
        temp_db.save_extraction("p1", "ext-1", sample_extraction)
        assert temp_db.get_extracted_paper_ids(["p1", "p2"]) == {"p1"}

    def test_get_extracted_paper_ids_empty_input(self, temp_db):
        assert temp_db.get_extracted_paper_ids([]) == set()
        assert temp_db.get_extracted_paper_ids(None) == set()


class TestChatSession:
    """对话会话测试"""

    def test_create_session(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1", "My Session")
        sessions = temp_db.get_chat_sessions("u1")
        assert len(sessions) >= 1
        assert sessions[0]["title"] == "My Session"

    def test_get_chat_history(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1")
        temp_db.save_chat_message("s1", "user", "Hello")
        temp_db.save_chat_message("s1", "assistant", "Hi there!")
        history = temp_db.get_chat_history("s1")
        assert len(history) == 2
        assert history[0]["role"] == "user"
        assert history[1]["content"] == "Hi there!"

    def test_prune_chat_history_keeps_recent(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1")
        for i in range(1, 7):
            temp_db.save_chat_message("s1", "user", "Q%d" % i)
            temp_db.save_chat_message("s1", "assistant", "A%d" % i)
        deleted = temp_db.prune_chat_history("s1", 4)
        history = temp_db.get_chat_history("s1")
        assert deleted == 8
        assert len(history) == 4
        assert history[0]["content"] == "Q5"
        assert history[-1]["content"] == "A6"

    def test_prune_chat_history_noop_within_limit(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1")
        temp_db.save_chat_message("s1", "user", "Hello")
        temp_db.save_chat_message("s1", "assistant", "Hi")
        deleted = temp_db.prune_chat_history("s1", 10)
        assert deleted == 0
        assert len(temp_db.get_chat_history("s1")) == 2

    def test_delete_session(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1", "To Delete")
        result = temp_db.delete_chat_session("s1")
        assert result is True
        sessions = temp_db.get_chat_sessions("u1")
        assert all(s["id"] != "s1" for s in sessions)

    def test_delete_nonexistent_session(self, temp_db):
        result = temp_db.delete_chat_session("nonexistent")
        assert result is False

    def test_toggle_favorite(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1", "Session")
        state = temp_db.toggle_session_favorite("s1")
        assert state is True
        state2 = temp_db.toggle_session_favorite("s1")
        assert state2 is False

    def test_rename_session(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1", "Old Name")
        result = temp_db.rename_session("s1", "New Name")
        assert result is True
        sessions = temp_db.get_chat_sessions("u1")
        assert sessions[0]["title"] == "New Name"

    def test_rename_nonexistent_session(self, temp_db):
        result = temp_db.rename_session("nonexistent", "Name")
        assert result is False

    def test_prune_chat_sessions(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        with temp_db.get_connection() as conn:
            for i in range(1, 13):
                ts = "2026-01-01T00:00:%02d" % i
                conn.execute(
                    "INSERT INTO chat_sessions (id, user_id, title, is_favorite, created_at, updated_at) "
                    "VALUES (?, ?, '', 0, ?, ?)",
                    ("s%d" % i, "u1", ts, ts),
                )
            conn.execute("UPDATE chat_sessions SET is_favorite = 1 WHERE id IN ('s1', 's2')")
            conn.commit()
        deleted = temp_db.prune_chat_sessions("u1", 10)
        sessions = temp_db.get_chat_sessions("u1")
        ids = {s["id"] for s in sessions}
        assert deleted == 2
        assert len(ids) == 10
        assert "s1" in ids and "s2" in ids
        assert "s3" not in ids and "s4" not in ids

    def test_create_session_prunes_over_limit(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        for i in range(1, 4):
            temp_db.create_chat_session("s%d" % i, "u1")
        temp_db.toggle_session_favorite("s1")
        temp_db.create_chat_session("s4", "u1")
        sessions = temp_db.get_chat_sessions("u1")
        ids = {s["id"] for s in sessions}
        assert len(ids) == 3
        assert "s1" in ids
        assert "s2" not in ids
        assert "s4" in ids

    def test_get_empty_history(self, temp_db):
        history = temp_db.get_chat_history("nonexistent")
        assert history == []

    def test_get_chat_session_user_id(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_chat_session("s1", "u1")
        assert temp_db.get_chat_session_user_id("s1") == "u1"
        assert temp_db.get_chat_session_user_id("nonexistent") is None


class TestComparison:
    """对比历史测试"""

    def test_save_comparison(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        # save_comparison 返回 None，不抛异常即成功
        temp_db.save_comparison("u1", ["p1", "p2"], {"report": "test report"})

    def test_get_comparisons_by_user(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.save_comparison("u1", ["p1", "p2"], {"report": "test"})
        # 查询用户的对比记录
        with temp_db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM comparison_history WHERE user_id=?", ("u1",)
            ).fetchall()
            assert len(rows) >= 1


class TestUsageAndQuota:
    """用量与配额测试"""

    def test_increment_usage(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.increment_usage("u1", "papers")
        summary = temp_db.get_user_usage_summary("u1")
        assert "papers" in summary or len(summary) > 0

    def test_usage_summary_has_all_limits(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        summary = temp_db.get_user_usage_summary("u1")
        assert "all_limits" in summary
        assert summary["all_limits"]["free"]["papers"] == 5
        assert summary["all_limits"]["pro"]["papers"] == 30
        assert summary["all_limits"]["enterprise"]["comparisons_per_day"] == 999

    def test_multiple_increments(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        for _ in range(5):
            temp_db.increment_usage("u1", "papers")
        summary = temp_db.get_user_usage_summary("u1")
        assert summary is not None

    def test_check_quota_free_user(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        for _ in range(25):
            temp_db.increment_usage("u1", "papers")
        allowed, current, limit = temp_db.check_quota("u1", "papers")
        assert allowed is True
        assert current == 0

    def test_check_quota_papers_counts_library_size(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        for i in range(5):
            temp_db.add_paper(f"p{i}", "u1", f"Paper {i}", f"p{i}.pdf", f"/tmp/p{i}.pdf")
        allowed, current, limit = temp_db.check_quota("u1", "papers")
        assert allowed is False
        assert current == 5
        assert limit == 5

    def test_delete_paper_frees_capacity(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        for i in range(5):
            temp_db.add_paper(f"p{i}", "u1", f"Paper {i}", f"p{i}.pdf", f"/tmp/p{i}.pdf")
        assert temp_db.check_quota("u1", "papers")[0] is False
        temp_db.delete_paper("p0")
        allowed, current, limit = temp_db.check_quota("u1", "papers")
        assert allowed is True
        assert current == 4

    def test_check_quota_daily_action_still_usage_based(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        for _ in range(5):
            temp_db.increment_usage("u1", "extractions_per_day")
        allowed, current, limit = temp_db.check_quota("u1", "extractions_per_day")
        assert allowed is False
        assert current >= 5

    def test_check_quota_unknown_action(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        allowed, current, limit = temp_db.check_quota("u1", "unknown_action")
        assert allowed is True


class TestEvalResults:
    """评测结果测试"""

    def test_save_eval_result(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        eid = temp_db.save_eval_result("u1", "paper", "p1", "extraction", {"overall": 4.5})
        assert eid is not None

    def test_get_eval_results(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.save_eval_result("u1", "paper", "p1", "extraction", {"overall": 4.0})
        temp_db.save_eval_result("u1", "paper", "p2", "extraction", {"overall": 3.5})
        results = temp_db.get_eval_results(user_id="u1")
        assert len(results) == 2

    def test_get_eval_summary(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.save_eval_result("u1", "paper", "p1", "extraction", {"overall": 4.0, "trustworthiness": {"level": "high"}})
        summary = temp_db.get_eval_summary(user_id="u1")
        assert summary["total_evaluations"] == 1
        assert summary["average_score"] == 4.0


class TestAdminOperations:
    """管理员操作测试"""

    def test_get_system_stats(self, temp_db):
        temp_db.create_user("u1", "user1", "u1@test.com", "hash")
        temp_db.create_user("u2", "user2", "u2@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Paper", "p.pdf", "/tmp/p.pdf")
        stats = temp_db.get_system_stats()
        assert "users" in stats
        assert "papers" in stats
        assert stats["users"]["total"] >= 2
        assert stats["papers"]["total"] >= 1

    def test_admin_get_all_users(self, temp_db):
        temp_db.create_user("u1", "alice", "a@test.com", "hash")
        temp_db.create_user("u2", "bob", "b@test.com", "hash")
        users = temp_db.admin_get_all_users()
        assert len(users) == 2

    def test_admin_search_users(self, temp_db):
        temp_db.create_user("u1", "alice", "a@test.com", "hash")
        temp_db.create_user("u2", "bob", "b@test.com", "hash")
        users = temp_db.admin_get_all_users("alice")
        assert len(users) == 1
        assert users[0]["username"] == "alice"

    def test_admin_update_user(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        result = temp_db.admin_update_user("u1", plan="paid")
        assert result is not None
        assert result["plan"] == "paid"

    def test_admin_update_nonexistent(self, temp_db):
        result = temp_db.admin_update_user("nonexistent", plan="paid")
        assert result is None

    def test_admin_delete_user(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Paper", "p.pdf", "/tmp/p.pdf")
        success = temp_db.admin_delete_user("u1")
        assert success is True
        assert temp_db.get_user_by_id("u1") is None
    def test_delete_user_account(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Paper", "p.pdf", "/tmp/p.pdf")
        temp_db.save_comparison("u1", ["p1"], {"summary": "x"})
        temp_db.create_plan_request("u1", "pro")
        temp_db.increment_usage("u1", "extractions")
        temp_db.save_eval_result("u1", "paper", "p1", "judge", {"score": 1})
        success = temp_db.delete_user_account("u1")
        assert success is True
        assert temp_db.get_user_by_id("u1") is None
        with temp_db.get_connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM papers WHERE user_id='u1'").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM comparison_history WHERE user_id='u1'").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM plan_requests WHERE user_id='u1'").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM user_usage WHERE user_id='u1'").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM eval_results WHERE user_id='u1'").fetchone()[0] == 0

    def test_count_admins(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        assert temp_db.count_admins() == 0
        temp_db.admin_update_user("u1", is_admin=1)
        assert temp_db.count_admins() == 1

    def test_admin_get_all_papers(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Paper 1", "p1.pdf", "/tmp/p1.pdf")
        temp_db.add_paper("p2", "u1", "Paper 2", "p2.pdf", "/tmp/p2.pdf")
        papers = temp_db.admin_get_all_papers()
        assert len(papers) == 2

    def test_admin_delete_paper(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.add_paper("p1", "u1", "Title", "file.pdf", "/tmp/file.pdf")
        success = temp_db.admin_delete_paper("p1")
        assert success is True
        assert temp_db.get_paper_by_id("p1") is None

def _seed_user_paper(temp_db, user_id="u1", paper_id="p1"):
    temp_db.create_user(user_id, "user1", user_id + "@test.com", "hash")
    temp_db.add_paper(paper_id, user_id, "Paper", "p.pdf", "/tmp/p.pdf")


def test_extraction_edit_save_get_clear(temp_db):
    _seed_user_paper(temp_db)
    temp_db.save_extraction_edit("p1", {"基础信息": {"title": "Edited"}})
    assert temp_db.get_extraction_edit("p1") == {"基础信息": {"title": "Edited"}}
    temp_db.clear_extraction_edit("p1")
    assert temp_db.get_extraction_edit("p1") is None


def test_extraction_edit_upsert(temp_db):
    _seed_user_paper(temp_db)
    temp_db.save_extraction_edit("p1", {"a": 1})
    temp_db.save_extraction_edit("p1", {"a": 2})
    assert temp_db.get_extraction_edit("p1") == {"a": 2}


def test_comparison_update_report_and_list(temp_db):
    _seed_user_paper(temp_db)
    cid = temp_db.save_comparison("u1", ["p1", "p2"], {"report": "orig", "citations": {}})
    assert isinstance(cid, int)
    temp_db.update_comparison_report(cid, "edited report")
    detail = temp_db.get_comparison_by_id(cid)
    assert detail["edited_result"] == "edited report"
    assert detail["edited_at"]
    rows = temp_db.list_comparisons("u1")
    assert len(rows) == 1
    assert rows[0]["comparison_result"]["report"] == "orig"
    assert rows[0]["edited_result"] == "edited report"

def test_comparison_delete(temp_db):
    _seed_user_paper(temp_db)
    cid = temp_db.save_comparison("u1", ["p1", "p2"], {"report": "orig", "citations": {}})
    assert temp_db.delete_comparison(cid) is True
    assert temp_db.get_comparison_by_id(cid) is None
    assert temp_db.delete_comparison(cid) is False


class TestPlanRequests:
    """升级申请测试"""

    def test_create_plan_request(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        req = temp_db.create_plan_request("u1", "pro")
        assert req["user_id"] == "u1"
        assert req["requested_plan"] == "pro"
        assert req["status"] == "pending"

    def test_duplicate_pending_request_dedup(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        req1 = temp_db.create_plan_request("u1", "pro")
        req2 = temp_db.create_plan_request("u1", "enterprise")
        assert req1["id"] == req2["id"]
        assert req2["requested_plan"] == "pro"

    def test_get_latest_plan_request(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        assert temp_db.get_latest_plan_request("u1") is None
        temp_db.create_plan_request("u1", "pro")
        req = temp_db.get_latest_plan_request("u1")
        assert req is not None
        assert req["status"] == "pending"

    def test_list_plan_requests(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        temp_db.create_user("u2", "user2", "u2@test.com", "hash")
        temp_db.create_plan_request("u1", "pro")
        temp_db.create_plan_request("u2", "enterprise")
        rows = temp_db.list_plan_requests()
        assert len(rows) == 2
        assert {r["user_id"] for r in rows} == {"u1", "u2"}
        assert rows[0]["username"]

    def test_handle_plan_request_approved(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        req = temp_db.create_plan_request("u1", "pro")
        updated = temp_db.handle_plan_request(req["id"], "approved")
        assert updated["status"] == "approved"
        assert temp_db.get_user_by_id("u1")["plan"] == "pro"

    def test_handle_plan_request_rejected(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        req = temp_db.create_plan_request("u1", "pro")
        updated = temp_db.handle_plan_request(req["id"], "rejected")
        assert updated["status"] == "rejected"
        assert temp_db.get_user_by_id("u1")["plan"] == "free"

    def test_handle_plan_request_nonexistent(self, temp_db):
        assert temp_db.handle_plan_request("nope", "approved") is None

    def test_handle_plan_request_invalid_status(self, temp_db):
        temp_db.create_user("u1", "user", "u@test.com", "hash")
        req = temp_db.create_plan_request("u1", "pro")
        with pytest.raises(ValueError):
            temp_db.handle_plan_request(req["id"], "bogus")



    def test_plan_columns_added(self, temp_db):
        with temp_db.get_connection() as conn:
            user_cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            assert "plan_expires_at" in user_cols
            order_cols = [r[1] for r in conn.execute("PRAGMA table_info(orders)").fetchall()]
            assert "period" in order_cols
            assert "months" in order_cols
            assert "plan_expires_at" in order_cols

    def test_migration_idempotent(self, temp_db):
        from src.services import database
        with temp_db.get_connection() as conn:
            database._migrate_add_plan_columns(conn)
            database._migrate_add_plan_columns(conn)  # 第二次运行不应报错
        with temp_db.get_connection() as conn:
            order_cols = [r[1] for r in conn.execute("PRAGMA table_info(orders)").fetchall()]
            assert order_cols.count("period") == 1


class TestEffectivePlan:
    def test_expired_pro_effective_free(self, temp_db):
        from datetime import datetime, timedelta
        temp_db.create_user(user_id="u-exp", username="exp", email="exp@test.com",
                            password_hash="h")
        past = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
        with temp_db.get_connection() as conn:
            conn.execute("UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?", (past, "u-exp"))
            conn.commit()
        assert temp_db.get_effective_plan("u-exp") == "free"
        # 配额按 free 计算
        assert temp_db.get_quota_limit("u-exp", "papers") == 5

    def test_active_pro_keeps_plan(self, temp_db):
        from datetime import datetime, timedelta
        temp_db.create_user(user_id="u-act", username="act", email="act@test.com",
                            password_hash="h")
        future = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
        with temp_db.get_connection() as conn:
            conn.execute("UPDATE users SET plan = 'pro', plan_expires_at = ? WHERE id = ?", (future, "u-act"))
            conn.commit()
        assert temp_db.get_effective_plan("u-act") == "pro"

    def test_permanent_pro_no_expiry(self, temp_db):
        temp_db.create_user(user_id="u-perm", username="perm", email="perm@test.com",
                            password_hash="h")
        with temp_db.get_connection() as conn:
            conn.execute("UPDATE users SET plan = 'pro' WHERE id = ?", ("u-perm",))
            conn.commit()
        assert temp_db.get_effective_plan("u-perm") == "pro"
