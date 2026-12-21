# -*- coding: utf-8 -*-
"""多领域系统模板测试。

覆盖：
1. ensure_domain_templates：每个领域包生成一个系统模板，旧硬编码模板被清除；
2. run_structured_extraction：系统模板按 domain 列路由到对应领域包；
3. extraction_agent.run_extraction(domain_name=...)：prompt 与字段结构来自对应领域包。
"""
import json
import os

import pytest

from src import config
from src.services import database as db

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


@pytest.fixture
def seeded_db(temp_db):
    """执行领域模板种子并返回 db 模块。"""
    db.ensure_domain_templates()
    return db


def _system_templates(database):
    with database.get_connection() as conn:
        return conn.execute(
            "SELECT id, name, description, domain FROM extraction_templates WHERE is_system = 1 ORDER BY domain"
        ).fetchall()


def test_each_domain_pack_becomes_a_system_template(seeded_db):
    rows = _system_templates(seeded_db)
    domains = {r["domain"] for r in rows}
    assert {"ai-papers", "legal-cases", "biology", "social-science"} <= domains
    names = {r["name"] for r in rows}
    assert "AI / 机器学习论文" in names
    assert "法学判例" in names


def test_legacy_hardcoded_template_is_removed(seeded_db):
    """旧版硬编码默认模板（is_system=1 且无 domain）必须被清除。"""
    rows = _system_templates(seeded_db)
    assert all(r["domain"] for r in rows)


def test_seeding_is_idempotent(seeded_db):
    before = len(_system_templates(seeded_db))
    db.ensure_domain_templates()
    after = len(_system_templates(seeded_db))
    assert before == after


def test_system_template_categories_match_pack_schema(seeded_db):
    rows = _system_templates(seeded_db)
    biology = next(r for r in rows if r["domain"] == "biology")
    tpl = db.get_template(biology["id"], None)
    cat_names = [c["name"] for c in tpl["categories"]]
    assert "研究问题与对象" in cat_names
    fields = {f["name"] for c in tpl["categories"] for f in c["fields"]}
    assert "model_organism" in fields
    assert "quantitative_results" in fields


def test_extract_routes_to_pack_domain(seeded_db, populated_db, monkeypatch):
    """系统模板的 domain 列必须透传到 run_extraction。"""
    from src.services import extraction as svc

    captured = {}

    def fake_run_extraction(paper_text, known_fields=None, schema=None, provider="extraction", domain_name=None):
        captured["domain_name"] = domain_name
        return {"extraction_result": {}, "extraction_error": False}

    monkeypatch.setattr(svc, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(svc, "get_paper_by_id", lambda pid: {"filepath": "/tmp/x.pdf"})
    monkeypatch.setattr(svc, "extract_pdf_metadata", lambda path: {"title": "T", "author": "A", "year": "2025"})
    monkeypatch.setattr(svc, "extract_text_from_pdf", lambda path: "short text")

    rows = _system_templates(seeded_db)
    legal = next(r for r in rows if r["domain"] == "legal-cases")
    svc.run_structured_extraction(populated_db["paper_id"], template_id=legal["id"], user_id=populated_db["user_id"])
    assert captured["domain_name"] == "legal-cases"


def test_extract_custom_template_has_no_domain(seeded_db, populated_db, monkeypatch):
    """自定义模板（无 domain）仍走 schema 派生路径。"""
    from src.services import extraction as svc

    captured = {}

    def fake_run_extraction(paper_text, known_fields=None, schema=None, provider="extraction", domain_name=None):
        captured["domain_name"] = domain_name
        captured["schema"] = schema
        return {"extraction_result": {}, "extraction_error": False}

    monkeypatch.setattr(svc, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(svc, "get_paper_by_id", lambda pid: {"filepath": "/tmp/x.pdf"})
    monkeypatch.setattr(svc, "extract_pdf_metadata", lambda path: {"title": "T", "author": "A", "year": "2025"})
    monkeypatch.setattr(svc, "extract_text_from_pdf", lambda path: "short text")

    user_id = populated_db["user_id"]
    tpl_id = db.create_template(
        user_id, "我的模板", "",
        [{"name": "甲", "fields": [{"name": "乙", "description": "丙"}]}],
    )
    svc.run_structured_extraction(populated_db["paper_id"], template_id=tpl_id, user_id=user_id)
    assert captured["domain_name"] is None
    assert captured["schema"] == {"甲": {"乙": "丙"}}


def test_agent_uses_pack_prompt_and_structure_for_domain(seeded_db, monkeypatch):
    """run_extraction(domain_name=...) 的 prompt 与合并结构必须来自对应领域包。"""
    from src.agents import extraction_agent as ea

    prompts_seen = []

    def fake_chat(messages, **kwargs):
        prompts_seen.append(messages[0]["content"])
        # 返回合法 bio 结构（部分字段），验证收敛到 bio field_structure
        return json.dumps({
            "研究问题与对象": {"research_question": "X 机制", "study_subject": "未提及", "model_organism": "小鼠模型"},
        }, ensure_ascii=False)

    monkeypatch.setattr(ea, "chat_completion", fake_chat)

    result = ea.run_extraction("短文本" * 100, domain_name="biology")
    assert result["extraction_error"] is False
    data = result["extraction_result"]
    # 合并结构收敛到 bio 的分类（ai-papers 的"核心技术"不应出现）
    assert "研究问题与对象" in data
    assert "核心技术" not in data
    assert data["研究问题与对象"]["research_question"] == "X 机制"

    # prompt 来自 bio 领域包（含生物医学规则），而不是 ai-papers
    assert any("生物医学" in p for p in prompts_seen)


def test_agent_default_still_uses_active_domain(seeded_db, monkeypatch):
    """不传 domain_name 时行为不变：使用默认领域包（DOMAIN_PACK）。"""
    from src.agents import extraction_agent as ea

    monkeypatch.setattr(ea, "chat_completion", lambda messages, **k: json.dumps({}, ensure_ascii=False))
    result = ea.run_extraction("短文本" * 100)
    assert result["extraction_error"] is False
    assert set(result["extraction_result"].keys()) == set(ea.ALL_FIELDS.keys())


def test_list_templates_endpoint_path_works(seeded_db):
    """回归：list_templates 内部曾调用已被重命名的旧函数导致 500。

    模板列表是系统模板展示的唯一数据源，必须有直接覆盖。
    """
    templates = db.list_templates("local-user")
    names = {t["name"] for t in templates}
    assert {"AI / 机器学习论文", "法学判例", "生物医学", "社会科学"} <= names
    assert all(t["is_system"] for t in templates if t["name"] in names)
