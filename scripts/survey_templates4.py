# -*- coding: utf-8 -*-
"""打印 run_extraction 与 run_structured_extraction 的精确现状（供补丁锚点）。"""
import sys
from pathlib import Path

pub = Path(sys.argv[1])

agent = (pub / "src" / "agents" / "extraction_agent.py").read_text(encoding="utf-8")
lines = agent.splitlines()
print("=== agent imports（前 20 行）===")
for i, line in enumerate(lines[:20], 1):
    print(f"{i}: {line}")
print()
print("=== agent run_extraction 函数 ===")
for i, line in enumerate(lines):
    if line.startswith("def run_extraction("):
        for j in range(i, min(i + 40, len(lines))):
            print(f"{j+1}: {lines[j]}")
        break

print()
print("=" * 70)
svc = (pub / "src" / "services" / "extraction.py").read_text(encoding="utf-8")
slines = svc.splitlines()
print("=== service run_structured_extraction ===")
for i, line in enumerate(slines):
    if line.startswith("def run_structured_extraction"):
        for j in range(i, min(i + 35, len(slines))):
            print(f"{j+1}: {slines[j]}")
        break
