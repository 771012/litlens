# -*- coding: utf-8 -*-
"""管理后台 API 路由测试"""
import json
import os
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


class TestAdminDashboard:
    """管理后台仪表盘测试"""

    def test_dashboard_admin_only(self, auth_client):
        response = auth_client.get("/api/admin/dashboard")
        assert response.status_code == 403

    def test_dashboard_success(self, admin_client):
        response = admin_client.get("/api/admin/dashboard")
        assert response.status_code == 200
        data = response.json()
        assert "users" in data
        assert "papers" in data


class TestAdminUsers:
    """管理后台用户管理测试"""

    def test_list_users_admin_only(self, auth_client):
        response = auth_client.get("/api/admin/users")
        assert response.status_code == 403

    def test_list_users_success(self, admin_client):
        response = admin_client.get("/api/admin/users")
        assert response.status_code == 200
        assert "users" in response.json()

    def test_search_users(self, admin_client, populated_db):
        response = admin_client.get("/api/admin/users?keyword=testuser")
        assert response.status_code == 200
        data = response.json()
        assert len(data["users"]) >= 1

    def test_update_user_plan(self, admin_client, populated_db):
        db = populated_db["db"]
        db.create_user("u2", "user2", "u2@test.com", "hash")
        response = admin_client.put("/api/admin/users/u2", json={
            "plan": "paid",
        })
        assert response.status_code == 200
        assert response.json()["user"]["plan"] == "paid"

    def test_update_nonexistent_user(self, admin_client):
        response = admin_client.put("/api/admin/users/nonexistent", json={
            "plan": "paid",
        })
        assert response.status_code == 404

    def test_delete_user(self, admin_client, populated_db):
        db = populated_db["db"]
        db.create_user("u2", "todelete", "del@test.com", "hash")
        response = admin_client.delete("/api/admin/users/u2")
        assert response.status_code == 200

class TestAdminPapers:
    """管理后台论文管理测试"""

    def test_list_papers_admin(self, admin_client, populated_db):
        response = admin_client.get("/api/admin/papers")
        assert response.status_code == 200
        assert "papers" in response.json()

    def test_search_papers_admin(self, admin_client, populated_db):
        response = admin_client.get("/api/admin/papers?keyword=Transformers")
        assert response.status_code == 200

    def test_delete_paper_admin(self, admin_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = admin_client.delete(f"/api/admin/papers/{paper_id}")
        assert response.status_code == 200

    def test_delete_nonexistent_paper_admin(self, admin_client):
        response = admin_client.delete("/api/admin/papers/nonexistent")
        assert response.status_code == 404

    def test_admin_routes_require_key(self, client):
        for path in ["/api/admin/dashboard", "/api/admin/users", "/api/admin/papers"]:
            response = client.get(path)
            assert response.status_code == 403

    def test_admin_routes_wrong_key(self, client):
        client.headers["X-Admin-Key"] = "wrong-key"
        response = client.get("/api/admin/dashboard")
        assert response.status_code == 403


class TestAdminPlanRequests:
    """升级申请审批测试"""

    def test_list_plan_requests_admin_only(self, auth_client):
        response = auth_client.get("/api/admin/plan-requests")
        assert response.status_code == 403

    def test_list_plan_requests(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.create_plan_request(user_id, "pro")
        response = admin_client.get("/api/admin/plan-requests")
        assert response.status_code == 200
        requests = response.json()["requests"]
        assert len(requests) == 1
        assert requests[0]["requested_plan"] == "pro"
        assert requests[0]["username"] == "testuser"

    def test_list_plan_requests_by_status(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        db.create_plan_request(user_id, "pro")
        response = admin_client.get("/api/admin/plan-requests?status=pending")
        assert len(response.json()["requests"]) == 1
        response = admin_client.get("/api/admin/plan-requests?status=approved")
        assert len(response.json()["requests"]) == 0

    def test_handle_plan_request_approved(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        req = db.create_plan_request(user_id, "pro")
        response = admin_client.post(
            f"/api/admin/plan-requests/{req['id']}/handle", json={"status": "approved"}
        )
        assert response.status_code == 200
        assert response.json()["request"]["status"] == "approved"
        assert db.get_user_by_id(user_id)["plan"] == "pro"

    def test_handle_plan_request_rejected(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        req = db.create_plan_request(user_id, "pro")
        response = admin_client.post(
            f"/api/admin/plan-requests/{req['id']}/handle", json={"status": "rejected"}
        )
        assert response.status_code == 200
        assert db.get_user_by_id(user_id)["plan"] == "free"

    def test_handle_plan_request_invalid_status(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        req = db.create_plan_request(user_id, "pro")
        response = admin_client.post(
            f"/api/admin/plan-requests/{req['id']}/handle", json={"status": "bogus"}
        )
        assert response.status_code == 400

    def test_handle_plan_request_nonexistent(self, admin_client):
        response = admin_client.post(
            "/api/admin/plan-requests/nope/handle", json={"status": "approved"}
        )
        assert response.status_code == 404

    def test_handle_plan_request_admin_only(self, auth_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        req = db.create_plan_request(user_id, "pro")
        response = auth_client.post(
            f"/api/admin/plan-requests/{req['id']}/handle", json={"status": "approved"}
        )
        assert response.status_code == 403


class TestAdminMonitor:
    """数据流监控中心测试"""

    MONITOR_PATHS = [
        "/api/admin/monitor/overview",
        "/api/admin/monitor/trend",
        "/api/admin/monitor/events",
        "/api/admin/monitor/llm",
    ]

    def test_monitor_routes_admin_only(self, auth_client):
        for path in self.MONITOR_PATHS:
            response = auth_client.get(path)
            assert response.status_code == 403

    def test_monitor_routes_require_auth(self, client):
        for path in self.MONITOR_PATHS:
            response = client.get(path)
            assert response.status_code == 403

    def test_monitor_overview_success(self, admin_client):
        response = admin_client.get("/api/admin/monitor/overview?days=1")
        assert response.status_code == 200
        data = response.json()
        assert "overview" in data
        assert "flows" in data
        assert "total" in data
        assert "auth" in data["flows"]

    def test_monitor_overview_counts_events(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record("auth", "login", user_id="u1", duration_ms=12.0)
        dfm.record("auth", "login", user_id="u1", duration_ms=8.0, status="error")
        dfm.record("chat", "send", user_id="u1", duration_ms=50.0)
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/overview?days=1")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 3
        assert data["total_errors"] == 1
        auth = next((x for x in data["overview"] if x["flow"] == "auth"), None)
        assert auth is not None
        assert auth["count"] == 2
        assert auth["error_count"] == 1

    def test_monitor_trend_success(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record("auth", "login", user_id="u1")
        dfm.record("chat", "send", user_id="u1")
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/trend?days=7&flows=auth,chat")
        assert response.status_code == 200
        data = response.json()
        assert "trend" in data
        flows = {row["flow"] for row in data["trend"]}
        assert "auth" in flows
        assert "chat" in flows

    def test_monitor_trend_flow_filter(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record("auth", "login", user_id="u1")
        dfm.record("chat", "send", user_id="u1")
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/trend?days=7&flows=chat")
        assert response.status_code == 200
        data = response.json()
        assert data["trend"]
        assert all(row["flow"] == "chat" for row in data["trend"])

    def test_monitor_events_filter(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record("auth", "login", user_id="u1", status="success", detail="ok")
        dfm.record("auth", "login", user_id="u1", status="error", detail="bad")
        dfm.record("chat", "send", user_id="u2", status="success", detail="hello")
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/events?limit=50&flow=chat")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert data["events"][0]["flow"] == "chat"
        response = admin_client.get("/api/admin/monitor/events?limit=50&status=error")
        data = response.json()
        assert data["total"] == 1
        assert data["events"][0]["status"] == "error"
        response = admin_client.get("/api/admin/monitor/events?limit=50&keyword=bad")
        data = response.json()
        assert data["total"] == 1
        assert "bad" in data["events"][0]["detail"]

    def test_monitor_llm_breakdown(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record_llm("chat", "gpt-4o", 120.0, tokens=1000, cost=0.01)
        dfm.record_llm("chat", "gpt-4o", 80.0, tokens=500, cost=0.005, is_error=True)
        dfm.record_llm("extraction", "gpt-4o-mini", 200.0, tokens=2000, cost=0.002)
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/llm?days=7")
        assert response.status_code == 200
        data = response.json()
        assert data["total_calls"] == 3
        assert data["total_tokens"] == 3500
        assert "llm" in data
        chat = next(
            (x for x in data["llm"] if x["flow"] == "chat" and x["model"] == "gpt-4o"),
            None,
        )
        assert chat is not None
        assert chat["count"] == 2
        assert chat["error_count"] == 1

    def test_monitor_prune_removes_expired_events(self, admin_client, temp_db):
        from datetime import datetime, timedelta
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        from src.services import database as db

        # 确保监控表已建（读路径走监控专用连接，不会污染 database 指标）
        dfm.get_recent_events(limit=1)

        # 直插一条超期事件（120 天前），再记录一条新鲜事件
        old_ts = (datetime.now() - timedelta(days=120)).isoformat(timespec="seconds")
        with db.get_connection() as conn:
            conn.execute(
                "INSERT INTO data_flow_events (ts, user_id, flow, action, status) VALUES (?, ?, 'auth', 'old_event', 'success')",
                (old_ts, ""),
            )
            conn.commit()
        dfm.record("auth", "fresh_event", user_id="u1")
        dfm.flush()

        pruned = dfm.prune(keep_days=90)
        assert pruned >= 1

        events = dfm.get_recent_events(limit=100)
        assert all(e["action"] != "old_event" for e in events)
        assert any(e["action"] == "fresh_event" for e in events)

    def test_monitor_migrates_stale_events_table(self):
        """历史残缺 data_flow_events 表（如仅含 id）应被自动迁移为完整结构"""
        import sqlite3
        import tempfile
        from src.services import data_flow_monitor as dfm_mod

        stale_path = os.path.join(tempfile.mkdtemp(), "stale.db")
        conn = sqlite3.connect(stale_path)
        conn.execute("CREATE TABLE data_flow_events (id INTEGER PRIMARY KEY AUTOINCREMENT)")
        conn.execute("INSERT INTO data_flow_events DEFAULT VALUES")
        conn.commit()
        conn.close()

        dfm_mod._ensure_schema(stale_path)
        conn = sqlite3.connect(stale_path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(data_flow_events)")]
        assert "ts" in cols
        assert "flow" in cols
        assert "meta_json" in cols
        # ???????????
        conn.execute(
            "INSERT INTO data_flow_events (ts, user_id, flow, action, status) "
            "VALUES ('2026-01-01T00:00:00', '', 'auth', 'login', 'success')"
        )
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM data_flow_events").fetchone()[0] == 1
        conn.close()
        # ???????????
        dfm_mod._ensure_schema(stale_path)

    def test_monitor_migrates_stale_table_keeps_ts_rows(self):
        """含 ts 列的历史表迁移时数据应被保留"""
        import sqlite3
        import tempfile
        from src.services import data_flow_monitor as dfm_mod

        stale_path = os.path.join(tempfile.mkdtemp(), "stale2.db")
        conn = sqlite3.connect(stale_path)
        conn.execute(
            "CREATE TABLE data_flow_events (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "ts TEXT NOT NULL, user_id TEXT DEFAULT '', flow TEXT NOT NULL, action TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO data_flow_events (ts, user_id, flow, action) "
            "VALUES ('2026-01-01T00:00:00', 'u1', 'auth', 'old_login')"
        )
        conn.commit()
        conn.close()

        dfm_mod._ensure_schema(stale_path)
        conn = sqlite3.connect(stale_path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(data_flow_events)")]
        assert "meta_json" in cols
        assert "duration_ms" in cols
        rows = conn.execute("SELECT id, ts, flow, action FROM data_flow_events").fetchall()
        assert len(rows) == 1
        assert rows[0][1] == "2026-01-01T00:00:00"
        assert rows[0][3] == "old_login"
        conn.close()



class TestMonitorEventDetail:
    """监控事件细节：meta_json 参与关键词检索，逐篇上传事件可追溯"""

    def test_keyword_matches_meta_json(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record(
            "library", "upload_file", user_id="u1", status="error",
            detail="page limit exceeded",
            meta={"filename": "needle-paper.pdf", "pages": 40},
        )
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/events?limit=50&keyword=needle-paper.pdf")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        event = data["events"][0]
        assert event["action"] == "upload_file"
        meta = json.loads(event["meta_json"])
        assert meta["filename"] == "needle-paper.pdf"
        assert meta["pages"] == 40

    def test_events_expose_per_file_meta(self, admin_client, temp_db):
        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.record(
            "library", "upload_file", user_id="u1", status="error",
            detail="big.pdf | 1948KB | 32p | too_many_pages",
            meta={
                "batch_id": "b1", "filename": "big.pdf", "status": "too_many_pages",
                "reason": "too many pages", "size_kb": 1948, "pages": 32,
            },
        )
        dfm.flush()
        response = admin_client.get("/api/admin/monitor/events?limit=50&status=error")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert "too_many_pages" in data["events"][0]["detail"]
        meta = json.loads(data["events"][0]["meta_json"])
        assert meta["batch_id"] == "b1"
        assert meta["status"] == "too_many_pages"
        assert meta["size_kb"] == 1948


class TestAdminRefundLedger:
    """管理后台退款台账测试（只读）"""

    def test_refunds_admin_only(self, auth_client):
        response = auth_client.get("/api/admin/refunds")
        assert response.status_code == 403

    def test_refunds_empty(self, admin_client):
        response = admin_client.get("/api/admin/refunds")
        assert response.status_code == 200
        data = response.json()
        assert data["refunds"] == []
        assert data["summary"]["total"] == 0

    def test_refunds_lists_records(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        order = db.create_payment_order(user_id, "WXADMIN001", "Pro 版", 1990, "pro")
        db.mark_payment_order_paid("WXADMIN001", "TX-1", "")
        db.create_refund(order["id"], user_id, "RFADMIN001", 1990, "用户申请退款")
        db.mark_refund_success("RFADMIN001", "WX-R-1", "")

        response = admin_client.get("/api/admin/refunds")
        assert response.status_code == 200
        data = response.json()
        assert len(data["refunds"]) == 1
        row = data["refunds"][0]
        assert row["out_refund_no"] == "RFADMIN001"
        assert row["out_trade_no"] == "WXADMIN001"
        assert row["username"] == "testuser"
        assert row["refund_fen"] == 1990
        assert row["order_status"] == "REFUNDED"
        assert data["summary"]["total"] == 1
        assert data["summary"]["success_count"] == 1
        assert data["summary"]["success_fen"] == 1990

    def test_refunds_filters_by_status_and_keyword(self, admin_client, populated_db):
        db = populated_db["db"]
        user_id = populated_db["user_id"]
        order = db.create_payment_order(user_id, "WXADMIN002", "Pro 版", 1990, "pro")
        db.create_refund(order["id"], user_id, "RFADMIN002", 1990, "处理中退款")

        assert len(admin_client.get("/api/admin/refunds?status=PROCESSING").json()["refunds"]) == 1
        assert admin_client.get("/api/admin/refunds?status=SUCCESS").json()["refunds"] == []
        assert len(admin_client.get("/api/admin/refunds?keyword=RFADMIN002").json()["refunds"]) == 1
        assert len(admin_client.get("/api/admin/refunds?keyword=testuser").json()["refunds"]) == 1
        assert admin_client.get("/api/admin/refunds?keyword=nobody").json()["refunds"] == []
