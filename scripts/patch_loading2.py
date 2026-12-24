# -*- coding: utf-8 -*-
"""移除全局 Loading：App.vue 与 api/index.js（基于当前磁盘状态精确锚点）。"""
import sys
from pathlib import Path

PUB = Path(sys.argv[1])
fails = []


def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        fails.append(f"{label}: 命中 {count} 次: {old[:70]!r}")
        return text
    return text.replace(old, new)


def cut(text, start, end, label):
    i = text.find(start)
    if i == -1:
        fails.append(f"{label}: 起始未找到: {start[:60]!r}")
        return text
    j = text.find(end, i + len(start))
    if j == -1:
        fails.append(f"{label}: 结束未找到: {end[:60]!r}")
        return text
    return text[:i] + text[j:]


# ══════════ App.vue ══════════
p = PUB / "frontend" / "src" / "App.vue"
text = p.read_text(encoding="utf-8")

# 1. overlay 模板块
text = cut(text,
    '    <el-overlay v-if="globalLoading"',
    "    </el-overlay>\n",
    "App overlay")

# 2. script：globalLoading 定义 → onMounted 之前（含 handleRequestStart/End、safetyTimeout）
text = cut(text,
    "const globalLoading = ref(false)",
    "onMounted(() => {",
    "App script")

# 3. onMounted（含注释行）
text = replace_once(text, """onMounted(() => {
  window.addEventListener('api:request-start', handleRequestStart)
  window.addEventListener('api:request-end', handleRequestEnd)
  // 单机模式没有令牌，但仍要拉一次用户信息，侧边栏才知道展示什么
  if (authApi.isLoggedIn() || isSingleUser()) {
""", """onMounted(() => {
  if (authApi.isLoggedIn() || isSingleUser()) {
""", "App onMounted")

# 4. onUnmounted
text = replace_once(text, """onUnmounted(() => {
  window.removeEventListener('api:request-start', handleRequestStart)
  window.removeEventListener('api:request-end', handleRequestEnd)
  if (loadingTimer) clearTimeout(loadingTimer)
  if (safetyTimeout) clearTimeout(safetyTimeout)
  stopUserStateSync()
})""", """onUnmounted(() => {
  stopUserStateSync()
})""", "App onUnmounted")

# 5. ElOverlay 导入
text = replace_once(text, "import { ElOverlay } from 'element-plus'\n", "", "App import")

# 6. 样式块
text = cut(text,
    "/* ===== Loading Overlay =====",
    "/* ===== Page Transitions =====",
    "App 样式")

if not any("App.vue" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK frontend/src/App.vue")
else:
    print("  SKIP frontend/src/App.vue")

# ══════════ api/index.js ══════════
p = PUB / "frontend" / "src" / "api" / "index.js"
text = p.read_text(encoding="utf-8")

# 1. 计数器
text = replace_once(text, "let pendingRequests = 0\n\n", "", "api 计数器")

# 2. 豁免注释 + isNoGlobalLoading 定义（含尾随空行）
text = cut(text,
    "// 带自身进度反馈的请求不触发全局 Loading：",
    "  /\\/extraction\\/[^/]+\\/extract$|\\/library\\/upload$|\\/comparison\\/compare$/.test(config.url)\n\n",
    "api 豁免块")

# 3. start 派发块
text = replace_once(text, """    pendingRequests++
    if (!isNoGlobalLoading(config)) {
      window.dispatchEvent(new CustomEvent('api:request-start'))
    }

""", "", "api start 块")

# 4. end 派发块 ×3
dead = """    pendingRequests--
    if (pendingRequests === 0) {
      window.dispatchEvent(new CustomEvent('api:request-end'))
    }

"""
count = text.count(dead)
if count == 3:
    text = text.replace(dead, "")
elif count == 2:
    # 最后一个可能紧邻文件尾/缺少尾随空行，逐个处理
    while dead in text:
        text = text.replace(dead, "", 1)
    # 收尾：可能剩一个无尾随空行的
    tail = dead.rstrip("\n")
    while tail in text:
        text = text.replace(tail, "", 1)
    print("  OK api/index.js end 块（2+尾随变体）")
else:
    fails.append(f"api end 块出现 {count} 次")

if not any("api/index.js" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK frontend/src/api/index.js")
else:
    print("  SKIP frontend/src/api/index.js")

print()
if fails:
    print(f"共 {len(fails)} 处失败：")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("PHASE OK")
