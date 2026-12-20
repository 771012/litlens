# -*- coding: utf-8 -*-
"""对比结果集合级缓存（方案 A）测试"""
from unittest.mock import patch

from src.services import comparison


def _enable_cache(monkeypatch):
    monkeypatch.setattr(comparison, "COMPARISON_RESULT_CACHE_ENABLED", True)


def test_same_set_hits_cache(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "report-v1", "citations": {"A1": {"text": "t"}}}) as mock_run:
        r1 = comparison.compare_papers([paper], lang="zh", user_id=user)
        r2 = comparison.compare_papers([paper], lang="zh", user_id=user)
    assert r1["report"] == "report-v1"
    assert r2["report"] == "report-v1"
    assert mock_run.call_count == 1  # 第二次命中缓存，不再走流水线


def test_set_order_insensitive(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    db = populated_db["db"]
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    db.add_paper(paper_id="test-paper-002", user_id=user, title="P2",
                 filename="p2.pdf", filepath="/tmp/p2.pdf", file_size=100)
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "r", "citations": {}}) as mock_run:
        comparison.compare_papers(["test-paper-002", paper], lang="zh", user_id=user)
        comparison.compare_papers([paper, "test-paper-002"], lang="zh", user_id=user)
    assert mock_run.call_count == 1  # 顺序无关


def test_lang_differs_misses(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "r", "citations": {}}) as mock_run:
        comparison.compare_papers([paper], lang="zh", user_id=user)
        comparison.compare_papers([paper], lang="en", user_id=user)
    assert mock_run.call_count == 2


def test_user_differs_misses(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    db = populated_db["db"]
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    db.create_user(user_id="user2", username="u2", email="u2@x.com",
                   password_hash="h", display_name="U2")
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "r", "citations": {}}) as mock_run:
        comparison.compare_papers([paper], lang="zh", user_id=user)
        comparison.compare_papers([paper], lang="zh", user_id="user2")
    assert mock_run.call_count == 2


def test_content_change_invalidates(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    db = populated_db["db"]
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "r", "citations": {}}) as mock_run:
        comparison.compare_papers([paper], lang="zh", user_id=user)
        db.update_paper(paper, {"title": "Renamed"})
        comparison.compare_papers([paper], lang="zh", user_id=user)
    assert mock_run.call_count == 2  # 内容变化 → 缓存键变化 → 重新计算


def test_clear_cache_invalidates(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    db = populated_db["db"]
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "r", "citations": {}}) as mock_run:
        comparison.compare_papers([paper], lang="zh", user_id=user)
        db.clear_comparison_cache()
        comparison.compare_papers([paper], lang="zh", user_id=user)
    assert mock_run.call_count == 2


def test_fail_open_when_cache_layer_broken(populated_db, monkeypatch):
    _enable_cache(monkeypatch)
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    # 缓存读写抛异常时，业务不受影响（fail-open）
    monkeypatch.setattr(comparison, "get_cached_comparison",
                        lambda key: (_ for _ in ()).throw(RuntimeError("cache broken")))
    monkeypatch.setattr(comparison, "save_cached_comparison",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cache broken")))
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "r", "citations": {}}) as mock_run:
        result = comparison.compare_papers([paper], lang="zh", user_id=user)
    assert result["report"] == "r"
    assert mock_run.call_count == 1


# === 失败结果：不入缓存、不复用旧的失败缓存 ===

def test_failed_result_not_cached(populated_db, monkeypatch):
    """Agent 抛异常时标记失败且不写缓存，下次仍重新计算"""
    _enable_cache(monkeypatch)
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    with patch("src.agents.comparison_agent.run_comparison",
               side_effect=Exception("LLM down")) as mock_run:
        r1 = comparison.compare_papers([paper], lang="zh", user_id=user)
        r2 = comparison.compare_papers([paper], lang="zh", user_id=user)
    assert r1["failed"] is True
    assert r2["failed"] is True
    assert mock_run.call_count == 2


def test_empty_report_treated_as_failure(populated_db, monkeypatch):
    """流水线返回空报告（LLM 空响应）时视为失败，不写缓存"""
    _enable_cache(monkeypatch)
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "", "citations": {}}) as mock_run:
        r1 = comparison.compare_papers([paper], lang="zh", user_id=user)
        r2 = comparison.compare_papers([paper], lang="zh", user_id=user)
    assert r1["failed"] is True
    assert r2["failed"] is True
    assert mock_run.call_count == 2


def test_stale_failed_cache_purged_and_recomputed(populated_db, monkeypatch):
    """库里已存在旧的失败缓存时，命中后作废重算，不复用错误结果"""
    _enable_cache(monkeypatch)
    db = populated_db["db"]
    paper = populated_db["paper_id"]
    user = populated_db["user_id"]
    key = comparison._comparison_cache_key([paper], "zh", user)
    db.save_cached_comparison(key, [paper], "zh", "对比分析生成失败: boom", {})
    with patch("src.agents.comparison_agent.run_comparison",
               return_value={"final_report": "# 报告\n有效内容", "citations": {}}) as mock_run:
        result = comparison.compare_papers([paper], lang="zh", user_id=user)
    assert mock_run.call_count == 1
    assert result["failed"] is False
    assert result["report"] == "# 报告\n有效内容"
    assert db.get_cached_comparison(key)["report"] == "# 报告\n有效内容"
