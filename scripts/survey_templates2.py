# -*- coding: utf-8 -*-
"""打印迁移模式、extract 端点、get_template_schema。"""
import sys
from pathlib import Path

db = Path(sys.argv[1]) / "src" / "services" / "database.py"
route = Path(sys.argv[1]) / "backend" / "routes" / "extraction.py"

lines = db.read_text(encoding="utf-8").splitlines()

print("=" * 70)
print("1. 迁移代码块（含 DB Migration 日志附近）")
print("=" * 70)
for i, line in enumerate(lines):
    if "DB Migration" in line:
        print(f"{i+1}: {line.strip()}")
        for j in range(i + 1, min(i + 12, len(lines))):
            print(f"    {lines[j]}")
        break

print()
print("=" * 70)
print("2. get_template_schema")
print("=" * 70)
for i, line in enumerate(lines):
    if line.startswith("def get_template_schema"):
        for j in range(i, min(i + 24, len(lines))):
            print(f"{j+1}: {lines[j]}")
        break

print()
print("=" * 70)
print("3. extract 端点（route 文件）")
print("=" * 70)
rlines = route.read_text(encoding="utf-8").splitlines()
for i, line in enumerate(rlines):
    if "extract" in line and ("@router" in line or "def " in line or "run_structured" in line):
        print(f"{i+1}: {line.strip()}")
