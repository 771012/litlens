# -*- coding: utf-8 -*-
"""打印 Library.vue 分类相关块的精确内容。"""
import sys
from pathlib import Path

lib = Path(sys.argv[1]) / "frontend" / "src" / "views" / "Library.vue"
lines = lib.read_text(encoding="utf-8").splitlines()
for span in ((82, 96), (128, 150), (165, 180), (200, 220)):
    for i in range(span[0] - 1, min(span[1], len(lines))):
        print(f"{i+1}: {lines[i]}")
    print("---")
