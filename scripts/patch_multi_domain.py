# -*- coding: utf-8 -*-
"""多领域系统模板 + 前端去领域化：批量补丁（逐条断言，防止静默改错）。"""
import sys
from pathlib import Path

PUB = Path(sys.argv[1])
fails = []


def patch(rel: str, replacements, kind="exact"):
    path = PUB / rel
    text = path.read_text(encoding="utf-8")
    original = text
    for i, (old, new) in enumerate(replacements, 1):
        if kind == "exact":
            count = text.count(old)
            if count != 1:
                fails.append(f"[{rel}] #{i} 命中 {count} 次（应为 1）:\n{old[:120]}")
                continue
            text = text.replace(old, new)
        else:  # regex
            new_text, count = re.subn(old, new, text)
            if count != 1:
                fails.append(f"[{rel}] #{i} regex 命中 {count} 次（应为 1）: {old[:80]}")
                continue
            text = new_text
    if not fails or not any(f.startswith(f"[{rel}]") for f in fails):
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"  OK {rel} ({len(replacements)} 处)")
    else:
        print(f"  SKIP {rel}（有失败项）")


import re  # noqa: E402

# ══════════════════ 1. database.py ══════════════════
db_path = PUB / "src" / "services" / "database.py"
text = db_path.read_text(encoding="utf-8")
ok = True

# 1a. 迁移函数：插在 _migrate_add_channel_column 之前
MIGRATION = '''def _migrate_add_template_domain(conn):
    """为 extraction_templates 增加 domain 列（记录系统模板来自哪个领域包）"""
    columns = [row[1] for row in conn.execute("PRAGMA table_info(extraction_templates)").fetchall()]
    if "domain" not in columns:
        conn.execute("ALTER TABLE extraction_templates ADD COLUMN domain TEXT DEFAULT ''")
        print("[DB Migration] Added domain to extraction_templates")


'''
anchor = "def _migrate_add_channel_column("
if text.count(anchor) != 1 or "_migrate_add_template_domain" in text:
    fails.append("[database.py] 迁移函数插入点异常")
    ok = False
else:
    text = text.replace(anchor, MIGRATION + anchor)

# 1b. 调用点
call_old = "        _migrate_add_plan_columns(conn)"
if text.count(call_old) != 1:
    fails.append("[database.py] 迁移调用点异常")
    ok = False
else:
    text = text.replace(call_old, call_old + "\n        _migrate_add_template_domain(conn)")

# 1c. 替换 ensure_default_template -> ensure_domain_templates
start = text.find("def ensure_default_template():")
end_anchor = "def list_templates("
end = text.find(end_anchor)
if start == -1 or end == -1 or end <= start:
    fails.append("[database.py] ensure_default_template 区块定位失败")
    ok = False
else:
    NEW = '''def ensure_domain_templates():
    """按领域包生成系统抽取模板（幂等）。

    每个领域包就是一个系统模板：名称/描述/分类/字段全部来自
    domains/<name>/（schema.json 为字段的唯一来源）。
    旧版硬编码的领域化默认模板（is_system=1 且未关联领域包）会被清除。
    """
    from src.domains import list_domains, load_domain

    with get_connection() as conn:
        legacy = conn.execute(
            "SELECT id FROM extraction_templates WHERE is_system = 1 AND (domain IS NULL OR domain = '')"
        ).fetchall()
        for row in legacy:
            legacy_id = row["id"]
            cat_ids = [r["id"] for r in conn.execute(
                "SELECT id FROM extraction_categories WHERE template_id = ?", (legacy_id,)
            ).fetchall()]
            for cat_id in cat_ids:
                conn.execute("DELETE FROM extraction_fields WHERE category_id = ?", (cat_id,))
            conn.execute("DELETE FROM extraction_categories WHERE template_id = ?", (legacy_id,))
            conn.execute("DELETE FROM extraction_templates WHERE id = ?", (legacy_id,))
        if legacy:
            logger.info("已清除 %d 个旧版硬编码系统模板", len(legacy))

        for pack_name in list_domains():
            try:
                pack = load_domain(pack_name)
            except Exception as exc:  # noqa: BLE001 - 单个领域包损坏不阻塞启动
                logger.warning("跳过损坏的领域包 %s: %s", pack_name, exc)
                continue

            exists = conn.execute(
                "SELECT id FROM extraction_templates WHERE is_system = 1 AND domain = ?",
                (pack.name,),
            ).fetchone()
            if exists:
                continue

            now = datetime.now().isoformat()
            cursor = conn.execute(
                """INSERT INTO extraction_templates
                   (user_id, name, description, is_default, is_system, domain, created_at, updated_at)
                   VALUES (NULL, ?, ?, 1, 1, ?, ?, ?)""",
                (pack.display_name("zh"), pack.description("zh"), pack.name, now, now),
            )
            template_id = cursor.lastrowid

            sort_cat = 0
            for cat_name, fields in pack.schema.items():
                cat_cursor = conn.execute(
                    "INSERT INTO extraction_categories (template_id, name, sort_order) VALUES (?, ?, ?)",
                    (template_id, cat_name, sort_cat),
                )
                cat_id = cat_cursor.lastrowid
                sort_cat += 1
                for sort_field, (field_name, field_desc) in enumerate(fields.items()):
                    conn.execute(
                        "INSERT INTO extraction_fields (category_id, name, description, sort_order) VALUES (?, ?, ?, ?)",
                        (cat_id, field_name, field_desc, sort_field),
                    )
            logger.info("已从领域包 %s 生成系统模板（id=%s）", pack.name, template_id)
        conn.commit()


'''
    text = text[:start] + NEW + text[end:]

# 1d. 删除 DEFAULT_TEMPLATE_NAME + DEFAULT_FIELDS 常量块
if ok:
    cstart = text.find("DEFAULT_TEMPLATE_NAME = ")
    if cstart == -1:
        # 已在上一分支被顺带删除？（不会）——单独定位
        fails.append("[database.py] 未找到 DEFAULT_TEMPLATE_NAME")
        ok = False
    else:
        fstart = text.find("DEFAULT_FIELDS = {", cstart)
        # 常量块结束：DEFAULT_FIELDS 的收尾独立 "}" 行
        fend = text.find("\n}", fstart)
        if fstart == -1 or fend == -1:
            fails.append("[database.py] DEFAULT_FIELDS 区块定位失败")
            ok = False
        else:
            text = text[:cstart] + text[fend + 2:]

if ok and fails == []:
    db_path.write_text(text, encoding="utf-8", newline="\n")
    print("  OK src/services/database.py")
else:
    print("  SKIP src/services/database.py")

# ══════════════════ 2. zh.js ══════════════════
patch("frontend/src/i18n/zh.js", [
    ("brandSub: 'AI 论文精读与横向对比',", "brandSub: '论文精读与横向对比',"),
    ("navLibrary: 'AI 论文文献库',", "navLibrary: '文献库',"),
    ("navChat: 'AI 论文对话',", "navChat: '文献对话',"),
    ("brandTitle1: 'AI/ML 论文',", "brandTitle1: '论文',"),
    ("brandDesc1: '专为 AI/ML 方向本科生、研究生与研究者打造的论文分析工具。',",
     "brandDesc1: '面向本科生、研究生与研究者打造的多领域论文分析工具。',"),
    ("title: 'AI 论文文献库',", "title: '文献库',"),
    ("desc: '本地 AI 论文 PDF 批量上传", "desc: '本地论文 PDF 批量上传"),
    ("title: 'AI 论文结构化抽取',", "title: '结构化抽取',"),
    ("desc: '针对 AI/ML 深度学习论文定制 · 精准提取模型、数据集、评价指标等核心要素',",
     "desc: '精准提取研究要素 · 内置多领域系统模板（AI/ML、法学、生物医学、社会科学），支持自定义模板',"),
    ("title: 'AI/ML 论文对比',", "title: '论文横向对比',"),
    ("title: 'AI 论文 Agent 对话',", "title: '文献 Agent 对话',"),
    ("desc: '基于已上传 AI 论文文献库 · 多轮深度科研交互 · 上下文持久化',",
     "desc: '基于已上传文献库 · 多轮深度交互 · 上下文持久化',"),
    ("subtitle: 'AI/ML 论文分析平台',", "subtitle: '论文分析平台',"),
    ("为科研用户提供 AI 论文结构化抽取", "为科研用户提供论文结构化抽取"),
    ("library: 'AI 论文文献库',", "library: '文献库',"),
    ("extraction: 'AI 论文结构化抽取',", "extraction: '结构化抽取',"),
    ("comparison: 'AI/ML 论文对比',", "comparison: '论文横向对比',"),
    ("chat: 'AI 论文 Agent 对话',", "chat: '文献 Agent 对话',"),
])

# ══════════════════ 3. en.js ══════════════════
patch("frontend/src/i18n/en.js", [
    ("brandSub: 'AI paper reading & comparison',", "brandSub: 'Paper reading & comparison',"),
    ("navChat: 'AI Paper Chat',", "navChat: 'Paper Chat',"),
    ("brandTitle1: 'AI/ML Papers',", "brandTitle1: 'Papers',"),
    ("brandDesc1: 'A paper analysis tool built for AI/ML students and researchers.',",
     "brandDesc1: 'A multi-domain paper analysis tool built for students and researchers.',"),
], kind="exact")
patch("frontend/src/i18n/en.js", [
    (r"desc: 'Batch-upload local AI paper PDFs[^']*'",
     "desc: 'Batch-upload local paper PDFs · persistent storage · incremental import · up to 5 at a time'"),
    (r"desc: 'Customized for AI/ML[^']*'",
     "desc: 'Precisely extracts research elements · built-in multi-domain system templates (AI/ML, legal, biomedical, social science), custom templates supported'"),
    ("title: 'AI Paper Chat',", "title: 'Paper Chat with Agent',"),
    ("subtitle: 'AI/ML Paper Analysis Platform',", "subtitle: 'Paper Analysis Platform',"),
    ("chat: 'AI Paper Chat',", "chat: 'Paper Chat',"),
], kind="regex")

# ══════════════════ 4. index.html / main.py / README ══════════════════
patch("frontend/index.html", [
    ('content="LitLens · AI 论文精读与对比分析工具"', 'content="LitLens · 论文精读与对比分析工具"'),
    ("<title>LitLens · AI 论文精读与横向对比</title>", "<title>LitLens · 论文精读与横向对比</title>"),
])
patch("backend/main.py", [
    ('description="AI 论文精读与横向对比：自带 API Key，本地部署，数据不出你的机器",',
     'description="论文精读与横向对比：多领域系统模板，自带 API Key，本地部署，数据不出你的机器",'),
])
patch("README.md", [
    ("# LitLens · AI 论文精读与横向对比", "# LitLens · 论文精读与横向对比"),
])

print()
if fails:
    print(f"共 {len(fails)} 处失败：")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("PHASE 1 ALL OK")
