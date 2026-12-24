# -*- coding: utf-8 -*-
"""打印 Comparison / Chat 需要补局部 loading 的模板区域。"""
import sys
from pathlib import Path

pub = Path(sys.argv[1])

for name, spans in (
    ("Comparison.vue", ((1, 30), (50, 90), (95, 130))),
    ("Chat.vue", ((1, 40), (55, 95))),
):
    text = (pub / "frontend" / "src" / "views" / name).read_text(encoding="utf-8")
    lines = text.splitlines()
    print("=" * 70)
    print(name)
    print("=" * 70)
    for span in spans:
        for i in range(span[0] - 1, min(span[1], len(lines))):
            print(f"{i+1}: {lines[i]}")
        print("---")
