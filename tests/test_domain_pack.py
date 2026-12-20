# -*- coding: utf-8 -*-
"""领域包（Domain Pack）测试。

覆盖三层：
1. 加载器：目录发现、校验、语言回退、占位符渲染；
2. 数据完整性：两个领域包的 schema / 维度 / prompt 互相独立；
3. 接线：extraction_agent / comparison_agent / paper_profile 的模块级常量
   必须来自领域包，而不是硬编码。

本文件在导入项目模块前会为缺失的三方依赖安装空壳，
因此在没有装 langgraph / openai / chromadb 的裸环境里也能运行。
"""
import json
from pathlib import Path

import pytest

from tests._dependency_stubs import install_stubs

install_stubs()

from src.domains import (  # noqa: E402
    DOMAINS_DIR,
    DomainPackError,
    active_domain_name,
    get_domain,
    list_domains,
    load_domain,
    reset_cache,
)
from src.domains import pack as pack_module  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_domain_cache():
    """每个用例前后都清空缓存，避免 DOMAIN_PACK 的 monkeypatch 串味。"""
    reset_cache()
    yield
    reset_cache()


# ══════════════════════════════════════════════════════════════
# 1. 目录发现
# ══════════════════════════════════════════════════════════════


def test_domains_dir_points_to_repo_root():
    assert DOMAINS_DIR.name == "domains"
    assert (DOMAINS_DIR / "ai-papers" / "domain.json").is_file()


def test_list_domains_contains_both_packs():
    names = list_domains()
    assert "ai-papers" in names
    assert "legal-cases" in names
    # _template 之类不含 domain.json 的目录不应被当成领域包
    for name in names:
        assert (DOMAINS_DIR / name / "domain.json").is_file()


def test_active_domain_defaults_to_ai_papers(monkeypatch):
    monkeypatch.delenv("DOMAIN_PACK", raising=False)
    assert active_domain_name() == "ai-papers"
    assert get_domain().name == "ai-papers"


def test_active_domain_respects_env(monkeypatch):
    monkeypatch.setenv("DOMAIN_PACK", "legal-cases")
    assert active_domain_name() == "legal-cases"
    assert get_domain().name == "legal-cases"


def test_load_domain_rejects_unknown_name():
    with pytest.raises(DomainPackError, match="不存在"):
        load_domain("no-such-domain")


def test_load_domain_rejects_illegal_name():
    with pytest.raises(DomainPackError, match="非法领域包名称"):
        load_domain("../etc/passwd")


def test_load_domain_is_cached():
    assert load_domain("ai-papers") is load_domain("ai-papers")


# ══════════════════════════════════════════════════════════════
# 2. 数据完整性
# ══════════════════════════════════════════════════════════════


def test_ai_papers_schema_shape():
    pack = get_domain("ai-papers")
    assert list(pack.schema) == ["基础信息", "核心技术", "实验配置", "对比基准", "论文短板"]
    assert sum(len(fields) for fields in pack.schema.values()) == 16
    assert pack.field_structure["基础信息"] == ["title", "authors", "year", "task_direction"]


def test_ai_papers_metadata_fields_covered():
    """代码里 _METADATA_FIELDS 依赖这三个字段名存在于 schema 中。"""
    pack = get_domain("ai-papers")
    from src.agents.extraction_agent import _METADATA_FIELDS

    for field in _METADATA_FIELDS:
        assert field in pack.field_structure["基础信息"]


def test_table_dimensions_per_language():
    pack = get_domain("ai-papers")
    zh = pack.table_dimensions("zh")
    en = pack.table_dimensions("en")
    assert len(zh) == len(en) == 8
    assert zh[0] == "研究任务/方向"
    assert en[0] == "Research task / direction"


def test_comparison_queries_present():
    pack = get_domain("ai-papers")
    assert len(pack.comparison_queries) == 5
    assert "研究任务和核心贡献" in pack.comparison_queries


def test_hallucination_config():
    pack = get_domain("ai-papers")
    assert "性别刻板印象" in pack.hallucination_patterns
    assert pack.min_english_terms == 3


def test_chunking_config():
    pack = get_domain("ai-papers")
    assert pack.chunk_param("max_chunks") == 8
    assert pack.chunk_param("chunk_size") == 12000
    assert pack.chunk_param("overlap") == 500
    assert "abstract" in pack.chunk_param("markers")


def test_not_mentioned_placeholders():
    pack = get_domain("ai-papers")
    assert pack.not_mentioned("zh") == "未提及"
    assert pack.not_mentioned("en") == "Not mentioned in the original text"
    # 表格单元格用更明确的文案
    assert pack.column_not_mentioned("zh") == "原文未提及"
    assert pack.column_not_mentioned("en") == "Not mentioned in the original text"


def test_eval_cases_parse():
    pack = get_domain("ai-papers")
    cases = pack.eval_cases()
    assert cases and all(isinstance(c, dict) for c in cases)
    assert all("id" in c for c in cases)


# ══════════════════════════════════════════════════════════════
# 3. Prompt 渲染
# ══════════════════════════════════════════════════════════════


def test_extraction_prompt_embeds_schema_as_json():
    pack = get_domain("ai-papers")
    prompt = pack.extraction_prompt("zh")
    assert "{{SCHEMA}}" not in prompt
    assert '"基础信息"' in prompt
    assert "需要提取的字段如下：" in prompt
    # JSON 可被解析回来
    body = prompt.split("需要提取的字段如下：", 1)[1].split("\n\n再次强调：", 1)[0].strip()
    assert json.loads(body) == pack.schema


def test_extraction_prompt_keeps_anti_hallucination_rules():
    prompt = get_domain("ai-papers").extraction_prompt()
    for rule in ("严禁推断", "未提及", "只提取原文表述", "保留英文原文"):
        assert rule in prompt


def test_custom_schema_replaces_field_structure():
    pack = get_domain("ai-papers")
    custom = {"自定义分类": {"自定义字段": "自定义说明"}}
    prompt = pack.extraction_prompt("zh", schema=custom)
    assert '"自定义分类"' in prompt
    # 反幻觉规则仍然在，只是字段结构被替换
    assert "严禁推断" in prompt
    assert '"基础信息"' not in prompt


def test_column_prompt_renders_dimensions_and_skeleton():
    pack = get_domain("ai-papers")
    prompt = pack.column_prompt("zh")
    assert "{{DIMENSIONS}}" not in prompt
    assert "{{COLUMN_SKELETON}}" not in prompt
    assert "1. 研究任务/方向" in prompt
    assert "### 研究任务/方向" in prompt
    assert "===COLUMN_START===" in prompt


def test_column_prompt_english():
    prompt = get_domain("ai-papers").column_prompt("en")
    assert "1. Research task / direction" in prompt


def test_analysis_and_profile_prompts_have_no_leftover_placeholders():
    pack = get_domain("ai-papers")
    for text in (pack.analysis_prompt("zh"), pack.analysis_prompt("en"),
                 pack.profile_prompt("zh"), pack.profile_prompt("en")):
        assert "{{" not in text


def test_prompt_files_are_cached():
    pack = get_domain("ai-papers")
    assert pack.prompt_template("extraction") is pack.prompt_template("extraction")


# ══════════════════════════════════════════════════════════════
# 4. 语言回退
# ══════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("zh", "zh"), ("zh-CN", "zh"), ("zh_CN", "zh"), ("en-US", "en"),
     ("EN", "en"), ("fr", "zh"), ("", "zh"), (None, "zh")],
)
def test_resolve_lang(raw, expected):
    assert get_domain("ai-papers").resolve_lang(raw) == expected


def test_extraction_prompt_falls_back_to_default_lang():
    """ai-papers 只提供中文抽取 prompt，英文请求应回退而不是报错。"""
    pack = get_domain("ai-papers")
    assert pack.extraction_prompt("en") == pack.extraction_prompt("zh")


def test_legal_pack_falls_back_for_english():
    pack = get_domain("legal-cases")
    assert pack.prompt_path("extraction", "en") is not None
    assert "法学" in pack.extraction_prompt("en")


# ══════════════════════════════════════════════════════════════
# 5. 两个领域包互相独立
# ══════════════════════════════════════════════════════════════


def test_legal_pack_schema_shape():
    pack = get_domain("legal-cases")
    assert "案件基本信息" in pack.schema
    assert "法律适用" in pack.schema
    assert sum(len(f) for f in pack.schema.values()) == 20
    assert pack.table_dimensions()[0] == "案由"


def test_legal_pack_prompts_differ_from_ai_papers():
    ai = get_domain("ai-papers")
    legal = get_domain("legal-cases")
    assert legal.extraction_prompt() != ai.extraction_prompt()
    assert legal.column_prompt() != ai.column_prompt()
    assert legal.analysis_prompt() != ai.analysis_prompt()
    assert legal.profile_prompt() != ai.profile_prompt()


def test_legal_pack_keeps_statute_fidelity_rule():
    prompt = get_domain("legal-cases").extraction_prompt()
    assert "法条引用必须保持原文表述" in prompt
    assert "不得虚构法条" in prompt


# ══════════════════════════════════════════════════════════════
# 6. 校验：坏领域包必须被拒绝
# ══════════════════════════════════════════════════════════════


def _make_pack(root: Path, *, schema: dict | None, templates: dict | None) -> Path:
    pack_dir = root / "broken"
    (pack_dir / "prompts").mkdir(parents=True)
    (pack_dir / "domain.json").write_text(
        json.dumps(
            {
                "name": "broken",
                "version": "0.0.1",
                "default_lang": "zh",
                "supported_langs": ["zh"],
                "table_dimensions": {"zh": ["维度"]},
                "comparison_queries": ["查询"],
                "hallucination_patterns": ["套话"],
                "not_mentioned": {"zh": "未提及"},
                "prompts": {k: f"prompts/{k}.md" for k in
                            ("extraction", "column", "analysis", "profile")},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (pack_dir / "schema.json").write_text(
        json.dumps(schema if schema is not None else {"分类": {"字段": "说明"}},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    default_templates = {
        "extraction": "规则\n需要提取的字段如下：\n{{SCHEMA}}\n\n再次强调：",
        "column": "{{DIMENSIONS}}\n{{COLUMN_SKELETON}}",
        "analysis": "分析",
        "profile": "档案",
    }
    default_templates.update(templates or {})
    for kind, text in default_templates.items():
        if text is None:
            continue
        (pack_dir / "prompts" / f"{kind}.md").write_text(text, encoding="utf-8")
    return pack_dir


def test_validate_accepts_well_formed_pack(tmp_path, monkeypatch):
    _make_pack(tmp_path, schema=None, templates=None)
    monkeypatch.setattr(pack_module, "DOMAINS_DIR", tmp_path)
    pack = load_domain("broken")
    assert pack.field_structure == {"分类": ["字段"]}


def test_validate_rejects_empty_schema(tmp_path, monkeypatch):
    _make_pack(tmp_path, schema={}, templates=None)
    monkeypatch.setattr(pack_module, "DOMAINS_DIR", tmp_path)
    with pytest.raises(DomainPackError, match="schema.json 为空"):
        load_domain("broken")


def test_validate_rejects_missing_prompt(tmp_path, monkeypatch):
    _make_pack(tmp_path, schema=None, templates={"analysis": None})
    (tmp_path / "broken" / "prompts" / "analysis.md").unlink(missing_ok=True)
    monkeypatch.setattr(pack_module, "DOMAINS_DIR", tmp_path)
    with pytest.raises(DomainPackError, match="缺少必需 prompt"):
        load_domain("broken")


def test_validate_rejects_extraction_prompt_without_placeholder(tmp_path, monkeypatch):
    _make_pack(tmp_path, schema=None, templates={"extraction": "没有占位符的提示词"})
    monkeypatch.setattr(pack_module, "DOMAINS_DIR", tmp_path)
    with pytest.raises(DomainPackError, match="缺少 \\{\\{SCHEMA\\}\\} 占位符"):
        load_domain("broken")


def test_validate_rejects_missing_table_dimensions(tmp_path, monkeypatch):
    _make_pack(tmp_path, schema=None, templates=None)
    domain_json = tmp_path / "broken" / "domain.json"
    data = json.loads(domain_json.read_text(encoding="utf-8"))
    data["table_dimensions"] = {}
    domain_json.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(pack_module, "DOMAINS_DIR", tmp_path)
    with pytest.raises(DomainPackError, match="table_dimensions 为空"):
        load_domain("broken")


def test_validate_rejects_invalid_json(tmp_path, monkeypatch):
    _make_pack(tmp_path, schema=None, templates=None)
    (tmp_path / "broken" / "domain.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(pack_module, "DOMAINS_DIR", tmp_path)
    with pytest.raises(DomainPackError, match="不是合法 JSON"):
        load_domain("broken")


# ══════════════════════════════════════════════════════════════
# 7. 接线：业务模块的常量必须来自领域包
# ══════════════════════════════════════════════════════════════


def test_extraction_agent_constants_come_from_domain():
    from src.agents import extraction_agent as ea

    pack = get_domain("ai-papers")
    assert ea.EXTRACTION_SYSTEM_PROMPT == pack.extraction_prompt("zh")
    assert ea.ALL_FIELDS == pack.field_structure
    assert ea._HALLUCINATION_PATTERNS == pack.hallucination_patterns
    assert ea.NOT_MENTIONED == "未提及"
    assert ea.MAX_CHUNKS == 8
    assert ea.CHUNK_SIZE == 12000
    assert ea._CHUNK_MARKERS == tuple(pack.chunk_param("markers"))


def test_extraction_agent_custom_schema_uses_domain_template():
    from src.agents import extraction_agent as ea

    prompt = ea._build_prompt_from_schema({"甲": {"乙": "丙"}})
    assert '"甲"' in prompt
    assert "严禁编造" in prompt


def test_comparison_agent_constants_come_from_domain():
    from src.agents import comparison_agent as ca

    pack = get_domain("ai-papers")
    assert ca.COMPARISON_QUERIES == pack.comparison_queries
    assert ca._column_system_prompt("zh") == pack.column_prompt("zh")
    assert ca._column_system_prompt("en") == pack.column_prompt("en")
    assert ca._not_mentioned("zh") == "原文未提及"
    assert ca._not_mentioned("en") == "Not mentioned in the original text"


def test_paper_profile_prompts_come_from_domain():
    from src.services import paper_profile as pp

    pack = get_domain("ai-papers")
    assert pp.PROFILE_PROMPT == pack.profile_prompt("zh")
    assert pp.PROFILE_PROMPT_EN == pack.profile_prompt("en")


def test_config_table_dimensions_come_from_domain():
    from src import config

    pack = get_domain("ai-papers")
    assert config.TABLE_DIMENSIONS == pack.table_dimensions("zh")
    assert config.TABLE_DIMENSIONS_EN == pack.table_dimensions("en")


def test_switching_domain_changes_prompts_end_to_end(monkeypatch):
    """换 DOMAIN_PACK 后重新加载业务模块，应得到完全不同的 prompt。

    这里用「另起一个模块名执行同一份源码」而不是 importlib.reload：
    reload 会替换 ``src.agents.extraction_agent`` 里的常量对象，
    使其它测试文件在收集期导入的 ``ALL_FIELDS`` 变成陈旧引用。
    """
    import importlib.util

    from src.agents import extraction_agent as ai_agent

    module_path = Path(ai_agent.__file__)

    def load_with_domain(domain: str, alias: str):
        monkeypatch.setenv("DOMAIN_PACK", domain)
        reset_cache()
        spec = importlib.util.spec_from_file_location(alias, module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    try:
        ai_prompt = ai_agent.EXTRACTION_SYSTEM_PROMPT
        legal = load_with_domain("legal-cases", "_extraction_agent_legal")
        assert legal.EXTRACTION_SYSTEM_PROMPT != ai_prompt
        assert "法学" in legal.EXTRACTION_SYSTEM_PROMPT
        assert "案件基本信息" in legal.EXTRACTION_SYSTEM_PROMPT
        assert "基础信息" not in legal.EXTRACTION_SYSTEM_PROMPT

        # 原模块不受影响
        assert ai_agent.EXTRACTION_SYSTEM_PROMPT == ai_prompt
    finally:
        monkeypatch.delenv("DOMAIN_PACK", raising=False)
        reset_cache()

    assert ai_agent.EXTRACTION_SYSTEM_PROMPT == get_domain("ai-papers").extraction_prompt("zh")
