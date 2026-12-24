# -*- coding: utf-8 -*-
"""行级清除 pendingRequests 相关块（缩进无关）。"""
import sys
from pathlib import Path

p = Path(sys.argv[1]) / "frontend" / "src" / "api" / "index.js"
lines = p.read_text(encoding="utf-8").splitlines()

out = []
i = 0
removed = {"counter": 0, "start": 0, "end": 0, "def": 0}
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    # 1. let pendingRequests = 0
    if stripped == "let pendingRequests = 0":
        removed["counter"] += 1
        i += 1
        if i < len(lines) and lines[i].strip() == "":
            i += 1
        continue

    # 2. 豁免注释 + isNoGlobalLoading 定义（注释开头 → 正则定义尾行）
    if stripped.startswith("// 带自身进度反馈的请求不触发全局 Loading"):
        j = i
        while j < len(lines) and ".test(config.url)" not in lines[j]:
            j += 1
        removed["def"] += 1
        i = j + 1
        if i < len(lines) and lines[i].strip() == "":
            i += 1
        continue

    # 3. start 派发块：pendingRequests++ 起连续 3 行（if / dispatch / }）
    if stripped == "pendingRequests++":
        removed["start"] += 1
        i += 4
        if i < len(lines) and lines[i].strip() == "":
            i += 1
        continue

    # 4. end 派发块：pendingRequests-- 起连续 3 行（if / dispatch / }）
    if stripped == "pendingRequests--":
        removed["end"] += 1
        i += 4
        continue

    out.append(line)
    i += 1

p.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"删除：计数器 {removed['counter']}，豁免块 {removed['def']}，start {removed['start']}，end {removed['end']}")
residual = [ln for ln in out if "pendingRequests" in ln or "isNoGlobalLoading" in ln]
print(f"残留引用: {len(residual)}")
for ln in residual:
    print("  ⚠", ln.strip()[:80])
sys.exit(1 if residual else 0)
