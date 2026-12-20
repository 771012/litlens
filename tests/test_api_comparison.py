# -*- coding: utf-8 -*-
"""对比路由结构化前置校验测试"""
import time
from unittest.mock import patch

from tests.conftest import auth_client, populated_db  # noqa: F401


def test_compare_requires_extraction(auth_client, populated_db):
    db = populated_db["db"]
    user_id = populated_db["user_id"]
    db.add_paper(
        paper_id="test-paper-002", user_id=user_id, title="Second Paper",
        filename="b.pdf", filepath="/tmp/b.pdf", authors="", file_size=1,
    )
    with patch("backend.routes.comparison.get_extraction", return_value=None):
        resp = auth_client.post(
            "/api/comparison/compare",
            json={"paper_ids": [populated_db["paper_id"], "test-paper-002"]},
        )
    assert resp.status_code == 400
    assert "尚未完成结构化抽取" in resp.json()["detail"]


def test_compare_passes_when_extraction_exists(auth_client, populated_db):
    db = populated_db["db"]
    user_id = populated_db["user_id"]
    db.add_paper(
        paper_id="test-paper-002", user_id=user_id, title="Second Paper",
        filename="b.pdf", filepath="/tmp/b.pdf", authors="", file_size=1,
    )
    ids = [populated_db["paper_id"], "test-paper-002"]
    with patch("backend.routes.comparison.get_extraction", return_value={"基础信息": {}}), \
         patch("backend.routes.comparison.compare_papers", return_value={"report": "r", "citations": {}}), \
         patch("backend.routes.comparison.save_comparison"), \
         patch("backend.routes.comparison.get_or_create_collection") as mock_col:
        mock_col.return_value.get.return_value = {"ids": ["x"]}
        resp = auth_client.post("/api/comparison/compare", json={"paper_ids": ids})
    assert resp.status_code == 200


def test_compare_returns_structured_citations(auth_client, populated_db):
    db = populated_db["db"]
    user_id = populated_db["user_id"]
    db.add_paper(
        paper_id="test-paper-002", user_id=user_id, title="Second Paper",
        filename="b.pdf", filepath="/tmp/b.pdf", authors="", file_size=1,
    )
    ids = [populated_db["paper_id"], "test-paper-002"]
    citations = {
        "A1": {
            "paper_id": populated_db["paper_id"], "paper_title": "P1", "paper_label": "A",
            "chunk_index": 1, "text": "raw chunk", "query": "q", "page_start": 1, "page_end": 2,
        },
        "A-S1": {
            "type": "structured", "paper_id": populated_db["paper_id"], "paper_title": "P1",
            "paper_label": "A", "chunk_index": 1, "text": "核心技术/model_architecture: Transformer",
            "query": "核心技术", "section": "核心技术", "field": "model_architecture", "value": "Transformer",
        },
    }
    with patch("backend.routes.comparison.get_extraction", return_value={"基础信息": {}}), \
         patch("backend.routes.comparison.compare_papers", return_value={"report": "r", "citations": citations}), \
         patch("backend.routes.comparison.save_comparison"), \
         patch("backend.routes.comparison.get_or_create_collection") as mock_col:
        mock_col.return_value.get.return_value = {"ids": ["x"]}
        resp = auth_client.post("/api/comparison/compare", json={"paper_ids": ids})
    assert resp.status_code == 200
    body = resp.json()["citations"]
    assert body["A-S1"]["type"] == "structured"
    assert body["A-S1"]["section"] == "核心技术"
    assert body["A-S1"]["value"] == "Transformer"
    assert body["A1"]["page_start"] == 1


def test_comparison_history_empty(auth_client):
    resp = auth_client.get("/api/comparison/history")
    assert resp.status_code == 200
    assert resp.json()["history"] == []


def test_comparison_history_lists_and_edited_flag(auth_client, populated_db):
    db = populated_db["db"]
    cid = db.save_comparison(populated_db["user_id"], [populated_db["paper_id"]], {"report": "r", "citations": {}})
    db.update_comparison_report(cid, "edited")
    resp = auth_client.get("/api/comparison/history")
    assert resp.status_code == 200
    items = resp.json()["history"]
    assert len(items) == 1
    assert items[0]["edited"] is True
    assert "Test Paper" in items[0]["titles"][0]


def test_comparison_get_detail_and_update(auth_client, populated_db):
    db = populated_db["db"]
    cid = db.save_comparison(populated_db["user_id"], [populated_db["paper_id"]], {"report": "orig", "citations": {}})
    resp = auth_client.put(f"/api/comparison/{cid}", json={"report": "edited report"})
    assert resp.status_code == 200
    detail = auth_client.get(f"/api/comparison/{cid}").json()
    assert detail["edited_result"] == "edited report"
    assert detail["report"] == "orig"


def test_comparison_get_other_user_forbidden(auth_client, populated_db):
    db = populated_db["db"]
    db.create_user("other-user", "other", "other@test.com", "hash")
    cid = db.save_comparison("other-user", [populated_db["paper_id"]], {"report": "r", "citations": {}})
    resp = auth_client.get(f"/api/comparison/{cid}")
    assert resp.status_code == 403

def test_comparison_delete_success(auth_client, populated_db):
    db = populated_db["db"]
    cid = db.save_comparison(populated_db["user_id"], [populated_db["paper_id"]], {"report": "r", "citations": {}})
    resp = auth_client.delete(f"/api/comparison/{cid}")
    assert resp.status_code == 200
    assert resp.json()["deleted"] is True
    assert auth_client.get(f"/api/comparison/{cid}").status_code == 404


def test_comparison_delete_not_found(auth_client, populated_db):
    resp = auth_client.delete("/api/comparison/999999")
    assert resp.status_code == 404


def test_comparison_delete_other_user_forbidden(auth_client, populated_db):
    db = populated_db["db"]
    db.create_user("other-user", "other", "other@test.com", "hash")
    cid = db.save_comparison("other-user", [populated_db["paper_id"]], {"report": "r", "citations": {}})
    resp = auth_client.delete(f"/api/comparison/{cid}")
    assert resp.status_code == 403


# === 失败对比：不落历史、隐藏并清理旧的失败历史 ===

def _two_paper_ids(db, populated_db):
    user_id = populated_db["user_id"]
    db.add_paper(
        paper_id="test-paper-002", user_id=user_id, title="Second Paper",
        filename="b.pdf", filepath="/tmp/b.pdf", file_size=1,
    )
    return [populated_db["paper_id"], "test-paper-002"]


def test_compare_failure_not_saved_to_history(auth_client, populated_db):
    db = populated_db["db"]
    ids = _two_paper_ids(db, populated_db)
    with patch("backend.routes.comparison.get_extraction", return_value={"基础信息": {}}), \
         patch("backend.routes.comparison.compare_papers",
               return_value={"report": "对比分析生成失败: boom", "citations": {}, "failed": True}), \
         patch("backend.routes.comparison.save_comparison") as mock_save, \
         patch("backend.routes.comparison.get_or_create_collection") as mock_col:
        mock_col.return_value.get.return_value = {"ids": ["x"]}
        resp = auth_client.post("/api/comparison/compare", json={"paper_ids": ids})
    assert resp.status_code == 500
    mock_save.assert_not_called()
    assert auth_client.get("/api/comparison/history").json()["history"] == []


def test_history_hides_and_removes_legacy_failed_records(auth_client, populated_db):
    db = populated_db["db"]
    user_id = populated_db["user_id"]
    paper_id = populated_db["paper_id"]
    failed_id = db.save_comparison(
        user_id, [paper_id], {"report": "对比分析生成失败: boom", "citations": {}})
    ok_id = db.save_comparison(
        user_id, [paper_id], {"report": "# 对比报告\n有效内容", "citations": {}})
    items = auth_client.get("/api/comparison/history").json()["history"]
    ids = [it["id"] for it in items]
    assert ok_id in ids
    assert failed_id not in ids
    assert db.get_comparison_by_id(failed_id) is None


def test_history_keeps_edited_legacy_failed_records(auth_client, populated_db):
    """用户手工编辑过的记录不清理，避免误删用户内容"""
    db = populated_db["db"]
    user_id = populated_db["user_id"]
    paper_id = populated_db["paper_id"]
    cid = db.save_comparison(
        user_id, [paper_id], {"report": "对比分析生成失败: boom", "citations": {}})
    db.update_comparison_report(cid, "用户补写的内容")
    items = auth_client.get("/api/comparison/history").json()["history"]
    assert [it["id"] for it in items] == [cid]
    assert db.get_comparison_by_id(cid) is not None


def test_compare_times_out_with_clear_error(auth_client, populated_db, monkeypatch):
    """对比分析超过后端整体超时时返回明确的超时错误（而非被前端/网关掐断）"""
    db = populated_db["db"]
    ids = _two_paper_ids(db, populated_db)
    monkeypatch.setattr("backend.routes.comparison.COMPARISON_TOTAL_TIMEOUT_SECONDS", 0.01)

    def _slow(*args, **kwargs):
        time.sleep(0.1)
        return {"report": "r", "citations": {}}

    with patch("backend.routes.comparison.get_extraction", return_value={"基础信息": {}}), \
         patch("backend.routes.comparison.compare_papers", side_effect=_slow), \
         patch("backend.routes.comparison.get_or_create_collection") as mock_col:
        mock_col.return_value.get.return_value = {"ids": ["x"]}
        resp = auth_client.post("/api/comparison/compare", json={"paper_ids": ids})
    assert resp.status_code == 500
    assert "超时" in resp.json()["detail"]
