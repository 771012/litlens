# -*- coding: utf-8 -*-
"""打印 en.js 对应 key 与测试对旧常量的引用。"""
import re
import sys
from pathlib import Path

pub = Path(sys.argv[1])

print("=== en.js 领域文案 ===")
text = (pub / "frontend" / "src" / "i18n" / "en.js").read_text(encoding="utf-8")
for i, line in enumerate(text.splitlines(), 1):
    if re.search(r"AI/ML|AI papers|AI paper|deep learning|machine learning", line, re.I):
        print(f"  {i}: {line.strip()[:95]}")

print()
print("=== zh.js 26-50 / 115-122 / 158-163 / 226-231 / 282-287 / 395-399 / 924-931 ===")
zh = (pub / "frontend" / "src" / "i18n" / "zh.js").read_text(encoding="utf-8").splitlines()
for span in ((26, 50), (115, 122), (158, 163), (226, 231), (282, 287), (395, 399), (924, 931)):
    for i in range(span[0] - 1, min(span[1], len(zh))):
        print(f"  {i+1}: {zh[i]}")
    print("  ---")

print()
print("=== 测试引用旧模板常量 ===")
for f in (pub / "tests").glob("*.py"):
    text = f.read_text(encoding="utf-8", errors="ignore")
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"ensure_default_template|DEFAULT_FIELDS|DEFAULT_TEMPLATE_NAME|系统默认模板", line):
            print(f"  {f.name}:{i}: {line.strip()[:90]}")

print()
print("=== index.html / main.py / README 领域文案 ===")
for rel in ("frontend/index.html", "backend/main.py", "README.md"):
    text = (pub / rel).read_text(encoding="utf-8")
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"AI 论文|AI/ML", line):
            print(f"  {rel}:{i}: {line.strip()[:90]}")
