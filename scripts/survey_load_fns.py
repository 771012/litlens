# -*- coding: utf-8 -*-
"""打印各页 load 函数精确文本（补局部 loading 的锚点）。"""
import sys
from pathlib import Path

pub = Path(sys.argv[1])

TARGETS = {
    "Library.vue": ["const loadPapers = async"],
    "Comparison.vue": ["const loadPapers = async", "const loadHistory = async"],
    "Chat.vue": ["const loadSessions = async", "const loadPapers = async"],
}

for name, fns in TARGETS.items():
    text = (pub / "frontend" / "src" / "views" / name).read_text(encoding="utf-8")
    lines = text.splitlines()
    print("=" * 70)
    print(name)
    print("=" * 70)
    for fn in fns:
        for i, line in enumerate(lines):
            if line.startswith(fn):
                depth = len(line) - len(line.lstrip())
                j = i
                print(f"{i+1}: {lines[j]}")
                j += 1
                while j < len(lines):
                    cur = lines[j]
                    if cur.strip() and not cur.startswith(" ") and not cur.startswith("}"):
                        break
                    if cur.strip() == "}" and len(cur) - len(cur.lstrip()) == depth:
                        print(f"{j+1}: {cur}")
                        break
                    print(f"{j+1}: {cur}")
                    j += 1
                print("---")
                break
