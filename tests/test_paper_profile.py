# -*- coding: utf-8 -*-
"""论文级档案缓存（方案 B）测试"""
from unittest.mock import patch

import src.services.paper_profile as pp
from src.services.paper_profile import (
    format_chunks,
    build_paper_digest,
    resolve_paper_context,
    paper_signature,
)


def _enable(monkeypatch):
    monkeypatch.setattr(pp, "PAPER_PROFILE_ENABLED", True)


def test_format_chunks():
    chunks = [
        {"citation_id": "A1", "query": "方法", "text": "uses transformer"},
        {"citation_id": "A2", "query": "数据集", "text": "uses ImageNet"},
    ]
    text = format_chunks(chunks)
    assert "[A1]" in text
    assert "transformer" in text
    assert "[A2]" in text
    assert "ImageNet" in text


@patch("src.services.paper_profile.chat_completion")
def test_build_paper_digest_saves_profile(mock_llm, temp_db, monkeypatch):
    _enable(monkeypatch)
    mock_llm.return_value = "任务: LLM; 方法: transformer [X1]; 数据: ImageNet [X2]"
    chunks = [
        {"citation_id": "X1", "query": "q", "text": "transformer text"},
        {"citation_id": "X2", "query": "q", "text": "imagenet text"},
    ]
    digest = build_paper_digest("p1", "u1", chunks, lang="zh")
    assert "transformer [X1]" in digest
    assert temp_db.get_paper_profile("p1") == digest


@patch("src.services.paper_profile.chat_completion")
def test_build_paper_digest_fails_open(mock_llm, temp_db, monkeypatch):
    _enable(monkeypatch)
    mock_llm.side_effect = Exception("LLM failed")
    chunks = [{"citation_id": "X1", "query": "q", "text": "x"}]
    assert build_paper_digest("p1", "u1", chunks) == ""


@patch("src.services.paper_profile.chat_completion")
def test_resolve_no_profile_builds_and_uses_chunks(mock_llm, temp_db, monkeypatch):
    _enable(monkeypatch)
    mock_llm.return_value = "digest content"
    chunks = [{"citation_id": "X1", "query": "q", "text": "text x"}]
    text, is_digest = resolve_paper_context("p1", "u1", chunks, lang="zh")
    assert is_digest is False
    assert "[X1]" in text
    assert temp_db.get_paper_profile("p1") == "digest content"


def test_resolve_cached_profile_reuses(temp_db, monkeypatch):
    _enable(monkeypatch)
    temp_db.save_paper_profile("p1", "u1", "cached digest [X1]", paper_signature("p1"))
    with patch("src.services.paper_profile.build_paper_digest") as mock_build:
        text, is_digest = resolve_paper_context(
            "p1", "u1", [{"citation_id": "X1", "query": "q", "text": "t"}]
        )
        mock_build.assert_not_called()
    assert is_digest is True
    assert text == "cached digest [X1]"


def test_resolve_disabled_uses_chunks(temp_db, monkeypatch):
    monkeypatch.setattr(pp, "PAPER_PROFILE_ENABLED", False)
    temp_db.save_paper_profile("p1", "u1", "cached digest", paper_signature("p1"))
    with patch("src.services.paper_profile.build_paper_digest") as mock_build:
        text, is_digest = resolve_paper_context(
            "p1", "u1", [{"citation_id": "X1", "query": "q", "text": "t"}]
        )
        mock_build.assert_not_called()
    assert is_digest is False
    assert "[X1]" in text


def test_resolve_stale_signature_rebuilds(temp_db, monkeypatch):
    """论文内容变化（签名不同）时旧档案视为失效，重新生成"""
    _enable(monkeypatch)
    temp_db.save_paper_profile("p1", "u1", "stale digest", "old-signature")
    with patch("src.services.paper_profile.build_paper_digest", return_value="fresh") as mock_build:
        text, is_digest = resolve_paper_context(
            "p1", "u1", [{"citation_id": "X1", "query": "q", "text": "t"}]
        )
        mock_build.assert_called_once()
    assert is_digest is False
    assert "[X1]" in text


def test_build_paper_digest_uses_neutral_label(mock_llm_patch=None):
    """档案生成请求使用中性编号，因而与论文所属集合无关"""
    with patch("src.services.paper_profile.chat_completion", return_value="digest") as mock_llm:
        build_paper_digest(
            "p1", "u1", [{"citation_id": "X1", "query": "q", "text": "chunk text"}]
        )
    user_msg = mock_llm.call_args.args[0][1]["content"]
    assert "[X1]" in user_msg
    assert "chunk text" in user_msg
