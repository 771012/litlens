# -*- coding: utf-8 -*-
"""文献库 API 路由测试"""
import os
import io
import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


@pytest.fixture(autouse=True)
def _embedding_available(monkeypatch):
    """本文件默认假定已配置向量模型（上传前置条件成立）。

    「未配置向量模型 → 上传被 400 拒绝」的路径由
    TestUploadPapers.test_upload_rejected_without_embedding 单独覆盖。
    """
    monkeypatch.setattr(
        "backend.routes.library.get_embedding_function", lambda: object()
    )


class TestListPapers:
    """论文列表测试"""

    def test_list_papers_empty(self, auth_client):
        response = auth_client.get("/api/library/papers")
        assert response.status_code == 200
        data = response.json()
        assert "papers" in data
        assert "total" in data

    def test_list_papers_unauthorized(self, client):
        response = client.get("/api/library/papers")
        assert response.status_code == 401

    def test_list_papers_with_search(self, auth_client, populated_db):
        response = auth_client.get("/api/library/papers?search=Transformers")
        assert response.status_code == 200
        data = response.json()
        assert len(data["papers"]) == 1

    def test_list_papers_search_no_match(self, auth_client, populated_db):
        response = auth_client.get("/api/library/papers?search=nonexistent")
        assert response.status_code == 200
        assert response.json()["total"] == 0

    def test_list_papers_with_category(self, auth_client, populated_db):
        db = populated_db["db"]
        db.update_paper_category(populated_db["paper_id"], "NLP")
        response = auth_client.get("/api/library/papers?category=NLP")
        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_list_papers_marks_unextracted_paper(self, auth_client, populated_db):
        """未抽取的论文应带 extracted=False"""
        response = auth_client.get("/api/library/papers")
        assert response.status_code == 200
        papers = response.json()["papers"]
        assert len(papers) == 1
        assert papers[0]["extracted"] is False

    def test_list_papers_marks_extracted_paper(self, auth_client, populated_db, sample_extraction):
        """已有抽取结果时该论文应带 extracted=True"""
        db = populated_db["db"]
        db.save_extraction(populated_db["paper_id"], "ext-001", sample_extraction)
        response = auth_client.get("/api/library/papers")
        assert response.status_code == 200
        papers = response.json()["papers"]
        assert papers[0]["id"] == populated_db["paper_id"]
        assert papers[0]["extracted"] is True


class TestUploadPapers:
    """论文上传测试"""

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_pdf_success(self, mock_meta, mock_text, mock_vector, auth_client):
        mock_meta.return_value = {"title": "Test Paper", "author": "Author", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some paper text"
        mock_vector.return_value = 5

        pdf_content = b"fake pdf content for upload test"
        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("test.pdf", pdf_content, "application/pdf")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1

    def test_upload_invalid_file_type(self, auth_client):
        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("test.txt", b"not a pdf", "text/plain")},
        )
        assert response.status_code == 400

    def test_upload_empty_filename(self, auth_client):
        # FastAPI 返回 422 当文件名为空字符串时
        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("", b"content", "application/pdf")},
        )
        assert response.status_code in (400, 422)

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_path_traversal(self, mock_meta, mock_text, mock_vector, auth_client):
        mock_meta.return_value = {"title": "Test", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "text"
        mock_vector.return_value = 1

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("../../../etc/passwd.pdf", b"content", "application/pdf")},
        )
        assert response.status_code == 200
        # 确认文件名已清理，不含路径分隔符
        uploaded = response.json()["uploaded"][0]
        assert ".." not in uploaded.get("title", "")

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_multiple_files(self, mock_meta, mock_text, mock_vector, auth_client):
        mock_meta.return_value = {"title": "Test", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        files = [
            ("files", ("paper1.pdf", b"fake pdf 1", "application/pdf")),
            ("files", ("paper2.pdf", b"fake pdf 2", "application/pdf")),
        ]
        response = auth_client.post("/api/library/upload", files=files)
        assert response.status_code == 200
        assert response.json()["count"] == 2

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_vector_failure_partial(self, mock_meta, mock_text, mock_vector, auth_client):
        mock_meta.return_value = {"title": "Test", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.side_effect = Exception("Vector error")

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("test.pdf", b"fake pdf content", "application/pdf")},
        )
        assert response.status_code == 200
        result = response.json()["uploaded"][0]
        assert result["status"] == "partial"


class TestUpdateCategory:
    """更新分类测试"""

    def test_update_category(self, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = auth_client.put(
            f"/api/library/papers/{paper_id}/category",
            json={"category": "深度学习"},
        )
        assert response.status_code == 200
        assert response.json()["category"] == "深度学习"

    def test_update_category_other_users_paper(self, auth_client, populated_db, temp_db):
        temp_db.create_user("other", "other", "other@test.com", "hash")
        temp_db.add_paper("other-paper", "other", "Other Paper", "op.pdf", "/tmp/op.pdf")
        response = auth_client.put(
            "/api/library/papers/other-paper/category",
            json={"category": "NLP"},
        )
        assert response.status_code == 403


class TestDeletePaper:
    """删除论文测试"""

    @patch("backend.routes.library.delete_paper_from_vector")
    def test_delete_paper_success(self, mock_vector, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = auth_client.delete(f"/api/library/papers/{paper_id}")
        assert response.status_code == 200
        assert response.json()["success"] is True

    def test_delete_nonexistent_paper(self, auth_client):
        response = auth_client.delete("/api/library/papers/nonexistent")
        assert response.status_code == 404

    def test_delete_other_users_paper(self, auth_client, populated_db, temp_db):
        temp_db.create_user("other", "other", "other@test.com", "hash")
        temp_db.add_paper("other-paper", "other", "Other Paper", "op.pdf", "/tmp/op.pdf")
        response = auth_client.delete("/api/library/papers/other-paper")
        assert response.status_code == 403


class TestSanitizeFilename:
    """文件名清理测试"""

    def test_sanitize_normal(self):
        from backend.routes.library import sanitize_filename
        assert sanitize_filename("paper.pdf") == "paper.pdf"

    def test_sanitize_path_traversal(self):
        from backend.routes.library import sanitize_filename
        result = sanitize_filename("../../etc/passwd.pdf")
        assert ".." not in result

    def test_sanitize_special_chars(self):
        from backend.routes.library import sanitize_filename
        result = sanitize_filename('paper<>:"|?*.pdf')
        assert "<" not in result
        assert ">" not in result

    def test_sanitize_chinese_chars(self):
        from backend.routes.library import sanitize_filename
        result = sanitize_filename("论文-测试.pdf")
        assert "论文" in result


class TestUpdatePaper:
    """编辑论文属性测试"""

    def test_update_paper_attributes(self, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = auth_client.put(
            f"/api/library/papers/{paper_id}",
            json={"title": "New Title", "authors": "A, B", "year": "2024",
                  "task_direction": "NLP", "category": "大模型"},
        )
        assert response.status_code == 200
        assert response.json()["success"] is True
        paper = populated_db["db"].get_paper_by_id(paper_id)
        assert paper["title"] == "New Title"
        assert paper["authors"] == "A, B"
        assert paper["year"] == "2024"
        assert paper["task_direction"] == "NLP"
        assert paper["category"] == "大模型"

    def test_update_paper_partial_fields(self, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = auth_client.put(
            f"/api/library/papers/{paper_id}",
            json={"year": "2023"},
        )
        assert response.status_code == 200
        paper = populated_db["db"].get_paper_by_id(paper_id)
        assert paper["year"] == "2023"
        assert paper["title"] == "Test Paper on Transformers"

    def test_update_paper_empty_title(self, auth_client, populated_db):
        response = auth_client.put(
            f"/api/library/papers/{populated_db['paper_id']}",
            json={"title": "   "},
        )
        assert response.status_code == 400

    def test_update_nonexistent_paper(self, auth_client):
        response = auth_client.put("/api/library/papers/nonexistent", json={"title": "X"})
        assert response.status_code == 404

    def test_update_other_users_paper(self, auth_client, populated_db, temp_db):
        temp_db.create_user("other", "other", "other@test.com", "hash")
        temp_db.add_paper("other-paper", "other", "Other Paper", "op.pdf", "/tmp/op.pdf")
        response = auth_client.put("/api/library/papers/other-paper", json={"title": "X"})
        assert response.status_code == 403

    @patch("backend.routes.library.update_paper_metadata")
    def test_update_title_syncs_vector_metadata(self, mock_vector, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        response = auth_client.put(
            f"/api/library/papers/{paper_id}",
            json={"title": "Changed Title"},
        )
        assert response.status_code == 200
        mock_vector.assert_called_once_with(paper_id, "Changed Title", "test-user-001")

    def test_update_title_unchanged_skips_vector(self, auth_client, populated_db):
        paper_id = populated_db["paper_id"]
        with patch("backend.routes.library.update_paper_metadata") as mock_vector:
            response = auth_client.put(
                f"/api/library/papers/{paper_id}",
                json={"title": "Test Paper on Transformers"},
            )
        assert response.status_code == 200
        mock_vector.assert_not_called()


class TestUploadFailureDetail:
    """上传失败明细：逐篇返回原因，count 只统计真正入库的论文"""

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    @patch("backend.routes.library.get_page_count")
    def test_upload_reports_per_file_reason_and_stored_count(
        self, mock_pages, mock_meta, mock_text, mock_vector, auth_client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_pages.side_effect = lambda path: 70 if "big" in str(path) else 5
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 5, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        files = [
            ("files", ("small.pdf", b"fake pdf small", "application/pdf")),
            ("files", ("big.pdf", b"fake pdf big", "application/pdf")),
        ]
        response = auth_client.post("/api/library/upload", files=files)
        assert response.status_code == 200
        data = response.json()

        assert data["count"] == 1
        assert data["success_count"] == 1
        assert data["failed_count"] == 1

        stored = data["uploaded"][0]
        assert stored["status"] == "success"
        assert stored["filename"] == "small.pdf"

        failed = data["uploaded"][1]
        assert failed["status"] == "too_many_pages"
        assert failed["filename"] == "big.pdf"
        assert failed["pages"] == 70
        assert failed["error"]

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_reports_too_large(self, mock_meta, mock_text, mock_vector, auth_client, tmp_path, monkeypatch):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        payload = b"%PDF-1.4" + b"0" * (11 * 1024 * 1024)
        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("huge.pdf", payload, "application/pdf")},
        )
        assert response.status_code == 200
        data = response.json()

        assert data["count"] == 0
        assert data["failed_count"] == 1
        item = data["uploaded"][0]
        assert item["status"] == "too_large"
        assert item["filename"] == "huge.pdf"
        assert item["size_kb"] >= 10 * 1024
        assert item["error"]
        assert item["limit"] == 10
        assert item["upgrade_suggested"] is True

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_reports_quota_exceeded_for_extra_files(
        self, mock_meta, mock_text, mock_vector, auth_client, temp_db, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        # populated_db 已有 1 篇，补到 4 篇：只剩 1 个容量
        for i in range(3):
            temp_db.add_paper(f"extra-{i}", "test-user-001", f"Extra {i}", f"extra{i}.pdf", f"/tmp/extra{i}.pdf")

        files = [
            ("files", ("a.pdf", b"fake pdf a", "application/pdf")),
            ("files", ("b.pdf", b"fake pdf b", "application/pdf")),
        ]
        response = auth_client.post("/api/library/upload", files=files)
        assert response.status_code == 200
        data = response.json()

        assert data["count"] == 1
        assert data["success_count"] == 1
        assert data["failed_count"] == 1
        blocked = data["uploaded"][1]
        assert blocked["status"] == "quota_exceeded"
        assert blocked["filename"] == "b.pdf"
        assert blocked["limit"] == 5
        assert blocked["limit_action"] == "papers"
        assert blocked["upgrade_suggested"] is True
        assert "5/5" in blocked["error"]

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_reports_every_file_when_library_full(
        self, mock_meta, mock_text, mock_vector, auth_client, temp_db, tmp_path, monkeypatch
    ):
        """论文库已满时不再整批 429，而是逐篇返回 quota_exceeded，便于前端展示与升级引导"""
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        for i in range(4):
            temp_db.add_paper(f"full-{i}", "test-user-001", f"Full {i}", f"full{i}.pdf", f"/tmp/full{i}.pdf")

        files = [
            ("files", ("x.pdf", b"fake pdf x", "application/pdf")),
            ("files", ("y.pdf", b"fake pdf y", "application/pdf")),
        ]
        response = auth_client.post("/api/library/upload", files=files)
        assert response.status_code == 200
        data = response.json()

        assert data["count"] == 0
        assert data["success_count"] == 0
        assert data["failed_count"] == 2
        assert [item["status"] for item in data["uploaded"]] == ["quota_exceeded", "quota_exceeded"]
        assert [item["filename"] for item in data["uploaded"]] == ["x.pdf", "y.pdf"]
        for item in data["uploaded"]:
            assert item["limit"] == 5
            assert item["upgrade_suggested"] is True
            assert "5/5" in item["error"]
            assert "30" in item["error"]

        listed = auth_client.get("/api/library/papers").json()
        assert listed["total"] == 5

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    @patch("backend.routes.library.get_page_count")
    def test_upload_records_per_file_monitor_events(
        self, mock_pages, mock_meta, mock_text, mock_vector, auth_client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_pages.side_effect = lambda path: 70 if "big" in str(path) else 5
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 5, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        files = [
            ("files", ("small.pdf", b"fake pdf small", "application/pdf")),
            ("files", ("big.pdf", b"fake pdf big", "application/pdf")),
        ]
        response = auth_client.post("/api/library/upload", files=files)
        assert response.status_code == 200

        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.flush()
        events = dfm.get_recent_events(flow="library", limit=50)
        file_events = [e for e in events if e["action"] == "upload_file"]
        assert len(file_events) == 2

        failed = [e for e in file_events if e["status"] == "error"]
        assert len(failed) == 1
        meta = json.loads(failed[0]["meta_json"])
        assert meta["filename"] == "big.pdf"
        assert meta["pages"] == 70
        assert meta["reason"]
        assert "big.pdf" in failed[0]["detail"]

        batch = [e for e in events if e["action"] == "upload"]
        assert len(batch) == 1
        assert "ok=1" in batch[0]["detail"]
        assert "failed=1" in batch[0]["detail"]
        assert batch[0]["status"] == "error"
        batch_meta = json.loads(batch[0]["meta_json"])
        assert batch_meta["failed"] == 1
        assert batch_meta["success"] == 1
        assert batch_meta["batch_id"]

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    def test_upload_all_success_marks_batch_success(self, mock_meta, mock_text, mock_vector, auth_client, tmp_path, monkeypatch):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 1, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("only.pdf", b"fake pdf", "application/pdf")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        assert data["failed_count"] == 0

        from src.services.data_flow_monitor import data_flow_monitor as dfm
        dfm.flush()
        events = dfm.get_recent_events(flow="library", limit=50)
        batch = [e for e in events if e["action"] == "upload"]
        assert len(batch) == 1
        assert batch[0]["status"] == "success"
        assert "failed=0" in batch[0]["detail"]


class TestUploadPageLimitPolicy:
    """页数上限策略：免费 60 页 / Pro 200 页，超限时给出可执行的升级引导"""

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    @patch("backend.routes.library.get_page_count")
    def test_free_plan_accepts_60_pages(
        self, mock_pages, mock_meta, mock_text, mock_vector, auth_client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_pages.return_value = 60
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 60, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("boundary.pdf", b"fake pdf", "application/pdf")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        assert data["failed_count"] == 0
        assert data["uploaded"][0]["pages"] == 60

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    @patch("backend.routes.library.get_page_count")
    def test_free_plan_rejects_61_pages_with_pro_hint(
        self, mock_pages, mock_meta, mock_text, mock_vector, auth_client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        mock_pages.return_value = 61
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 61, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("over.pdf", b"fake pdf", "application/pdf")},
        )
        assert response.status_code == 200
        item = response.json()["uploaded"][0]
        assert item["status"] == "too_many_pages"
        assert item["pages"] == 61
        assert item["limit"] == 60
        assert item["limit_action"] == "max_pages_per_paper"
        assert item["upgrade_suggested"] is True
        assert "61" in item["error"]
        assert "200" in item["error"]

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    @patch("backend.routes.library.get_page_count")
    def test_pro_plan_rejects_250_pages_with_enterprise_hint(
        self, mock_pages, mock_meta, mock_text, mock_vector, auth_client, temp_db, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        with temp_db.get_connection() as conn:
            conn.execute("UPDATE users SET plan = ? WHERE id = ?", ("pro", "test-user-001"))
            conn.commit()

        mock_pages.return_value = 250
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 250, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("huge_pages.pdf", b"fake pdf", "application/pdf")},
        )
        assert response.status_code == 200
        item = response.json()["uploaded"][0]
        assert item["status"] == "too_many_pages"
        assert item["limit"] == 200
        assert item["upgrade_suggested"] is True
        assert "1000" in item["error"]

    @patch("backend.routes.library.add_paper_to_vector")
    @patch("backend.routes.library.extract_text_from_pdf")
    @patch("backend.routes.library.extract_pdf_metadata")
    @patch("backend.routes.library.get_page_count")
    def test_enterprise_plan_has_no_upgrade_hint(
        self, mock_pages, mock_meta, mock_text, mock_vector, auth_client, temp_db, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("backend.routes.library.PDF_DIR", tmp_path)
        with temp_db.get_connection() as conn:
            conn.execute("UPDATE users SET plan = ? WHERE id = ?", ("enterprise", "test-user-001"))
            conn.commit()

        mock_pages.return_value = 1200
        mock_meta.return_value = {"title": "Test Paper", "author": "", "page_count": 1200, "subject": "", "creation_date": ""}
        mock_text.return_value = "Some text"
        mock_vector.return_value = 3

        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("epic.pdf", b"fake pdf", "application/pdf")},
        )
        assert response.status_code == 200
        item = response.json()["uploaded"][0]
        assert item["status"] == "too_many_pages"
        assert item["limit"] == 1000
        assert item["upgrade_suggested"] is False

    @patch("backend.routes.library.get_embedding_function")
    def test_upload_rejected_without_embedding(self, mock_emb, auth_client):
        """未配置向量模型：上传在处理任何文件之前被整体拒绝"""
        mock_emb.return_value = None
        response = auth_client.post(
            "/api/library/upload",
            files={"files": ("test.pdf", b"fake pdf content", "application/pdf")},
        )
        assert response.status_code == 400
        assert "向量模型" in response.text
