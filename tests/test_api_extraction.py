# -*- coding: utf-8 -*-
"""抽取路由配额测试"""
from unittest.mock import patch

from tests.conftest import auth_client, populated_db  # noqa: F401


def test_extract_quota_exceeded(auth_client, populated_db):
    paper_id = populated_db["paper_id"]
    with patch("backend.routes.extraction.run_structured_extraction") as mock_run,          patch("backend.routes.extraction.check_quota", return_value=(False, 10, 10)):
        resp = auth_client.post(f"/api/extraction/{paper_id}/extract")
    mock_run.assert_not_called()
    assert resp.status_code == 429


def test_extract_success_increments_usage(auth_client, populated_db):
    paper_id = populated_db["paper_id"]
    with patch("backend.routes.extraction.run_structured_extraction") as mock_run,          patch("backend.routes.extraction.increment_usage") as mock_inc:
        mock_run.return_value = {
            "extraction_result": {"基础信息": {}},
            "extraction_error": False,
            "known_fields": {},
        }
        resp = auth_client.post(f"/api/extraction/{paper_id}/extract")
    assert resp.status_code == 200
    assert resp.json()["extracted"] is True
    mock_inc.assert_called_once()
