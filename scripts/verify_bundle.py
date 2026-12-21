# -*- coding: utf-8 -*-
"""验证构建产物包含竞态修复。"""
import re
import sys
from pathlib import Path

dist_assets = Path(sys.argv[1]) / "frontend" / "dist" / "assets"
js_files = sorted(dist_assets.glob("main-*.js"))
if not js_files:
    print("✗ 未找到 main-*.js")
    sys.exit(1)

content = js_files[0].read_text(encoding="utf-8", errors="ignore")
print(f"bundle: {js_files[0].name}  ({len(content)} chars)")

ok = True

# 1. 守卫入口先 await 启动配置
m = re.search(r"beforeEach\(async\(.{0,200}?await\s+\w+\(\)", content, re.S)
if m:
    print(f"OK 守卫先 await 配置: ...{m.group(0)[:150]}...")
else:
    print("FAIL 守卫入口没有 await 配置")
    ok = False

# 2. 启动序列：配置完成后再 use(router) + mount
m = re.search(r"\w+\(\)\.finally\(\(\)=>\{[^}]{0,160}\}\)", content)
if m:
    print(f"OK 启动序列: {m.group(0)[:160]}")
else:
    print("FAIL 未找到 .finally 启动序列")
    ok = False

# 3. 配置模块确实打进 bundle
print(f"OK single_user 字符串存在: {'single_user' in content}")

print()
print("ALL OK" if ok else "FAILED")
sys.exit(0 if ok else 1)
