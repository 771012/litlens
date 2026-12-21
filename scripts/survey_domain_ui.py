# -*- coding: utf-8 -*-
"""调研：领域文案 / 分类 UI / 模板选择逻辑。"""
import re
import sys
from pathlib import Path

PUB = Path(sys.argv[1])

print("=" * 70)
print("1. zh.js / en.js 里的领域文案（AI/ML、深度学习等）")
print("=" * 70)
for lang in ("zh.js", "en.js"):
    text = (PUB / "frontend" / "src" / "i18n" / lang).read_text(encoding="utf-8")
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"AI/ML|AI 论文|深度学习|机器学习|模型、数据集", line):
            print(f"  {lang}:{i}: {line.strip()[:90]}")

print()
print("=" * 70)
print("2. Library.vue 分类相关代码")
print("=" * 70)
lib = (PUB / "frontend" / "src" / "views" / "Library.vue").read_text(encoding="utf-8")
for i, line in enumerate(lib.splitlines(), 1):
    if re.search(r"category|Category", line):
        print(f"  {i}: {line.strip()[:90]}")

print()
print("=" * 70)
print("3. Extraction.vue 模板逻辑（script 段）")
print("=" * 70)
ext = (PUB / "frontend" / "src" / "views" / "Extraction.vue").read_text(encoding="utf-8")
for i, line in enumerate(ext.splitlines(), 1):
    if re.search(r"selectedTemplateId|loadTemplates|templates\s*=|templateDetail|isSystemTemplate|canCreateTemplate", line):
        print(f"  {i}: {line.strip()[:90]}")

print()
print("=" * 70)
print("4. 上传流程里的分类")
print("=" * 70)
for f in (PUB / "frontend" / "src" / "composables").glob("*.js"):
    text = f.read_text(encoding="utf-8")
    for i, line in enumerate(text.splitlines(), 1):
        if "category" in line.lower():
            print(f"  {f.name}:{i}: {line.strip()[:90]}")

print()
print("=" * 70)
print("5. 后端是否有预设分类")
print("=" * 70)
for f in (PUB / "backend" / "routes").glob("*.py"):
    text = f.read_text(encoding="utf-8", errors="ignore")
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"自然语言处理|强化学习", line):
            print(f"  {f.name}:{i}: {line.strip()[:90]}")
db = (PUB / "src" / "services" / "database.py").read_text(encoding="utf-8", errors="ignore")
for i, line in enumerate(db.splitlines(), 1):
    if re.search(r"自然语言处理|强化学习", line):
        print(f"  database.py:{i}: {line.strip()[:90]}")
