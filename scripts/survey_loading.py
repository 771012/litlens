# -*- coding: utf-8 -*-
"""摸排全局 Loading 机制触点与各页局部加载状态。"""
import re
import sys
from pathlib import Path

pub = Path(sys.argv[1])
src = pub / "frontend" / "src"


def scan(label, pattern, files=None, flags=0):
    print("=" * 70)
    print(label)
    print("=" * 70)
    targets = files or sorted(src.rglob("*.vue")) + sorted(src.rglob("*.js"))
    for f in targets:
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(pattern, line, flags):
                rel = f.relative_to(pub)
                print(f"  {rel}:{i}: {line.strip()[:95]}")


print("### 1. 全局 Loading 机制的所有触点")
scan("api:request / globalLoading / pendingRequests / loading-pulse",
     r"api:request|globalLoading|pendingRequests|loading-pulse|safetyTimeout|isNoGlobalLoading|common\.loading")

print()
print("### 2. 全屏 overlay（el-overlay / fullscreen）")
scan("el-overlay / fullscreen",
     r"el-overlay|fullscreen|height:\s*100vh.*loading|position:\s*fixed",
     flags=re.I)

print()
print("### 3. 各页已有的局部加载状态（v-loading / xxxLoading / loading ref）")
scan("局部 loading",
     r"v-loading|:loading=|const \w*[lL]oading\w* = ref|Loading = ref",
     files=sorted((src / "views").glob("*.vue")) + sorted((src / "components").glob("*.vue")))

print()
print("### 4. 数据加载函数（loadXxx / fetch）在哪些页")
for f in sorted((src / "views").glob("*.vue")):
    text = f.read_text(encoding="utf-8")
    hits = [f"  {i}: {line.strip()[:80]}" for i, line in enumerate(text.splitlines(), 1)
            if re.search(r"onMounted|const load\w+ = async", line)]
    if hits:
        print(f"  [{f.name}]")
        print("\n".join(hits[:8]))
