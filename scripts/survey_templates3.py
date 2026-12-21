# -*- coding: utf-8 -*-
"""打印 get_template 与迁移调用点。"""
import sys
from pathlib import Path

db = Path(sys.argv[1]) / "src" / "services" / "database.py"
lines = db.read_text(encoding="utf-8").splitlines()

print("=== get_template ===")
for i, line in enumerate(lines):
    if line.startswith("def get_template("):
        for j in range(i, min(i + 22, len(lines))):
            print(f"{j+1}: {lines[j]}")
        break

print()
print("=== 迁移函数调用点（_migrate_* 被谁调用）===")
for i, line in enumerate(lines):
    if "_migrate_add_edited_columns(" in line and "def" not in line:
        start = max(0, i - 8)
        for j in range(start, min(i + 10, len(lines))):
            print(f"{j+1}: {lines[j]}")
        break

print()
print("=== init_db 里迁移相关行 ===")
for i, line in enumerate(lines):
    if "_migrate" in line and ("(" in line and "def" not in line):
        print(f"{i+1}: {line.strip()}")
