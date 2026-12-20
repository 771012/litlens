# -*- coding: utf-8 -*-
"""论文级检索片段缓存（方案 D）+ 对比列缓存（方案 C）测试"""
import threading
from unittest.mock import patch

from src.agents import comparison_agent as ca
from src.config import TABLE_DIMENSIONS


def _enable(monkeypatch):
    monkeypatch.setattr(ca, "PAPER_RETRIEVAL_CACHE_ENABLED", True)
    monkeypatch.setattr(ca, "PAPER_COLUMN_CACHE_ENABLED", True)


def _fake_search(query, user_id=None, paper_id_filter=None, top_k=3):
    return [{
        "document": f"{paper_id_filter}|{query} 的原文片段",
        "metadata": {"page_start": 1, "page_end": 2},
    }]


class _FakeLLM:
    """按 flow 返回不同响应，并统计各 flow 的调用次数（线程安全，配合并行列生成）"""

    def __init__(self):
        self.flows = {}
        self._lock = threading.Lock()

    def calls(self, flow):
        with self._lock:
            return self.flows.get(flow, 0)

    def __call__(self, messages, **kwargs):
        flow = kwargs.get("flow", "")
        with self._lock:
            self.flows[flow] = self.flows.get(flow, 0) + 1
        if flow == "comparison_column":
            lines = ["===COLUMN_START==="]
            for dim in TABLE_DIMENSIONS:
                lines.append(f"### {dim}")
                lines.append(f"{dim} 内容 [X1]")
            lines.append("===COLUMN_END===")
            return "\n".join(lines)
        if flow == "profile":
            return "档案内容 [X1]"
        return "## 核心分析结论\n共识 [A1]\n\n## Research Gap 分析\n### 未解决的问题\n无"


def _setup(db, user_id, paper_ids):
    for pid in paper_ids:
        db.add_paper(paper_id=pid, user_id=user_id, title=f"Paper {pid}",
                     filename=f"{pid}.pdf", filepath=f"/tmp/{pid}.pdf", file_size=1000)


def _run(paper_ids, user_id, llm):
    with patch("src.agents.comparison_agent.search_papers", side_effect=_fake_search) as search, \
            patch("src.agents.comparison_agent.chat_completion", side_effect=llm):
        return ca.run_comparison(paper_ids, lang="zh", user_id=user_id), search


def test_caches_reused_within_same_set(populated_db, monkeypatch):
    """同一集合第二次对比：检索片段与论文列均命中缓存"""
    _enable(monkeypatch)
    db = populated_db["db"]
    user = populated_db["user_id"]
    paper = populated_db["paper_id"]
    llm = _FakeLLM()

    with patch("src.agents.comparison_agent.search_papers", side_effect=_fake_search) as search, \
            patch("src.agents.comparison_agent.chat_completion", side_effect=llm):
        ca.run_comparison([paper], lang="zh", user_id=user)
        first_search, first_columns = search.call_count, llm.calls("comparison_column")
        ca.run_comparison([paper], lang="zh", user_id=user)

    assert first_search == len(ca.COMPARISON_QUERIES)
    assert first_columns == 1
    assert search.call_count == first_search  # 检索片段缓存命中，无重复向量检索
    assert llm.calls("comparison_column") == 1  # 论文列缓存命中
    assert llm.calls("comparison") == 2  # 分析仍是集合级，每次重新生成


def test_overlapping_set_reuses_existing_columns(populated_db, monkeypatch):
    """3 篇对比后再对比这 3 篇 + 1 篇新增：只生成新增论文的列"""
    _enable(monkeypatch)
    db = populated_db["db"]
    user = populated_db["user_id"]
    p1 = populated_db["paper_id"]
    _setup(db, user, ["c-p2", "c-p3", "c-p4"])
    llm = _FakeLLM()

    with patch("src.agents.comparison_agent.search_papers", side_effect=_fake_search) as search, \
            patch("src.agents.comparison_agent.chat_completion", side_effect=llm):
        ca.run_comparison([p1, "c-p2", "c-p3"], lang="zh", user_id=user)
        assert llm.calls("comparison_column") == 3
        searches_after_first = search.call_count

        ca.run_comparison([p1, "c-p2", "c-p3", "c-p4"], lang="zh", user_id=user)

    assert llm.calls("comparison_column") == 4  # 只有新增论文重新生成列
    assert search.call_count - searches_after_first == len(ca.COMPARISON_QUERIES)  # 只检索新增论文


def test_reused_column_citations_match_current_labels(populated_db, monkeypatch):
    """复用列时中性编号被重写为当前集合标签，引用不错篇"""
    _enable(monkeypatch)
    db = populated_db["db"]
    user = populated_db["user_id"]
    p1 = populated_db["paper_id"]
    _setup(db, user, ["c-p2", "c-p3"])
    llm = _FakeLLM()

    first, _ = _run([p1, "c-p2"], user, llm)
    second, _ = _run([p1, "c-p2", "c-p3"], user, llm)

    assert "[A1]" in first["final_report"]
    assert "[X" not in second["final_report"]
    assert "[C1]" in second["final_report"]  # c-p3 在新集合中标签为 C
    assert second["citations"]["C1"]["paper_id"] == "c-p3"
    assert second["citations"]["C1"]["paper_label"] == "C"
    assert second["citations"]["C1"]["text"].startswith("c-p3|")


def test_content_change_invalidates_paper_caches(populated_db, monkeypatch):
    """论文内容变化 → 签名变化 → 检索片段与列缓存同时失效"""
    _enable(monkeypatch)
    db = populated_db["db"]
    user = populated_db["user_id"]
    paper = populated_db["paper_id"]
    llm = _FakeLLM()

    with patch("src.agents.comparison_agent.search_papers", side_effect=_fake_search) as search, \
            patch("src.agents.comparison_agent.chat_completion", side_effect=llm):
        ca.run_comparison([paper], lang="zh", user_id=user)
        searches_after_first = search.call_count
        db.update_paper(paper, {"title": "Renamed"})
        ca.run_comparison([paper], lang="zh", user_id=user)

    assert llm.calls("comparison_column") == 2
    assert search.call_count - searches_after_first == len(ca.COMPARISON_QUERIES)


def test_column_cache_fail_open(populated_db, monkeypatch):
    """列缓存层异常时对比仍正常完成（fail-open）"""
    _enable(monkeypatch)
    user = populated_db["user_id"]
    paper = populated_db["paper_id"]
    llm = _FakeLLM()

    def _boom(*args, **kwargs):
        raise RuntimeError("cache broken")

    monkeypatch.setattr(ca, "get_cached_paper_column", _boom)
    monkeypatch.setattr(ca, "get_cached_paper_chunks", _boom)
    monkeypatch.setattr(ca, "save_cached_paper_column", _boom)
    with patch("src.agents.comparison_agent.search_papers", side_effect=_fake_search), \
            patch("src.agents.comparison_agent.chat_completion", side_effect=llm):
        result = ca.run_comparison([paper], lang="zh", user_id=user)

    assert "对比表格" in result["final_report"]
    assert llm.calls("comparison_column") == 1


def test_all_columns_empty_marks_failure(populated_db, monkeypatch):
    """全部列生成失败时空表格，不产生看似成功的报告"""
    _enable(monkeypatch)
    user = populated_db["user_id"]
    paper = populated_db["paper_id"]

    def _empty_column(messages, **kwargs):
        return ""

    with patch("src.agents.comparison_agent.search_papers", side_effect=_fake_search), \
            patch("src.agents.comparison_agent.chat_completion", side_effect=_empty_column):
        result = ca.run_comparison([paper], lang="zh", user_id=user)

    assert result["table"] == ""
    assert result["final_report"] is not None
