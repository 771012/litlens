# -*- coding: utf-8 -*-
"""移除全局全屏 Loading 机制，各页补局部 v-loading。逐条断言。"""
import re
import sys
from pathlib import Path

PUB = Path(sys.argv[1])
fails = []


def cut(text: str, start: str, end: str, keep_end: bool = False, label: str = "") -> str:
    """删除 [start, end) 或 [start, end] 区间。"""
    i = text.find(start)
    if i == -1:
        fails.append(f"{label}: 起始锚点未找到: {start[:60]!r}")
        return text
    j = text.find(end, i + len(start))
    if j == -1:
        fails.append(f"{label}: 结束锚点未找到: {end[:60]!r}")
        return text
    if keep_end:
        j += len(end)
    return text[:i] + text[j:]


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        fails.append(f"{label}: 命中 {count} 次（应为 1）: {old[:70]!r}")
        return text
    return text.replace(old, new)


# ══════════════════ App.vue ══════════════════
p = PUB / "frontend" / "src" / "App.vue"
text = p.read_text(encoding="utf-8")

# 1. 模板 overlay 块
overlay_start = '    <el-overlay v-if="globalLoading"'
overlay_end = "    </el-overlay>\n"
if overlay_start in text:
    i = text.find(overlay_start)
    j = text.find(overlay_end, i)
    if j == -1:
        fails.append("App.vue: overlay 结束未找到")
    else:
        text = text[:i] + text[j + len(overlay_end):]
else:
    fails.append("App.vue: overlay 起始未找到")

# 2. script 逻辑块
text = cut(text, "const globalLoading = ref(false)", "onMounted(() => {", label="App.vue script")

# 3. onMounted / onUnmounted
text = replace_once(text, """onMounted(() => {
  window.addEventListener('api:request-start', handleRequestStart)
  window.addEventListener('api:request-end', handleRequestEnd)
  if (authApi.isLoggedIn() || isSingleUser()) {
""", """onMounted(() => {
  if (authApi.isLoggedIn() || isSingleUser()) {
""", "App.vue onMounted")

text = replace_once(text, """onUnmounted(() => {
  window.removeEventListener('api:request-start', handleRequestStart)
  window.removeEventListener('api:request-end', handleRequestEnd)
  if (loadingTimer) clearTimeout(loadingTimer)
  if (safetyTimeout) clearTimeout(safetyTimeout)
  stopUserStateSync()
})""", """onUnmounted(() => {
  stopUserStateSync()
})""", "App.vue onUnmounted")

# 4. ElOverlay 导入
text = replace_once(text, "import { ElOverlay } from 'element-plus'\n", "", "App.vue import")

# 5. 样式块
text = cut(text, "/* ===== Loading Overlay =====", "/* ===== Page Transitions =====", label="App.vue 样式")

if not any("App.vue" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK frontend/src/App.vue")
else:
    print("  SKIP frontend/src/App.vue")

# ══════════════════ api/index.js ══════════════════
p = PUB / "frontend" / "src" / "api" / "index.js"
text = p.read_text(encoding="utf-8")

text = cut(text, "// 带自身进度反馈的请求不触发全局 Loading：", "      }\n", label="api/index.js 豁免注释")
text = replace_once(text, "let pendingRequests = 0\n", "", "api/index.js 计数")
dead = """    pendingRequests--
    if (pendingRequests === 0) {
      window.dispatchEvent(new CustomEvent('api:request-end'))
    }
"""
count = text.count(dead)
if count == 3:
    text = text.replace(dead, "")
elif count == 0:
    fails.append("api/index.js: end 派发块未找到")
else:
    fails.append(f"api/index.js: end 派发块出现 {count} 次（应为 3）")

start_evt = """    pendingRequests++
    if (!isNoGlobalLoading(config)) {
      window.dispatchEvent(new CustomEvent('api:request-start'))
    }
"""
if text.count(start_evt) == 1:
    text = text.replace(start_evt, "")
else:
    fails.append(f"api/index.js: start 派发块 {text.count(start_evt)} 次")

if not any("api/index.js" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK frontend/src/api/index.js")
else:
    print("  SKIP frontend/src/api/index.js")

# ══════════════════ views：补局部 v-loading ══════════════════
# Library.vue
p = PUB / "frontend" / "src" / "views" / "Library.vue"
text = p.read_text(encoding="utf-8")
text = replace_once(text,
    'const categoryFilter = ref(\'\')\n',
    'const categoryFilter = ref(\'\')\nconst listLoading = ref(false)\n',
    "Library ref")
text = replace_once(text,
    "const loadPapers = async () => {\n  try {",
    "const loadPapers = async () => {\n  listLoading.value = true\n  try {",
    "Library loadPapers 头")
text = replace_once(text,
    "    ElMessage.error(t('library.msgLoadFailed', { msg: error.message }))\n  }\n}",
    "    ElMessage.error(t('library.msgLoadFailed', { msg: error.message }))\n  } finally {\n    listLoading.value = false\n  }\n}",
    "Library loadPapers 尾")
text = replace_once(text,
    '<el-table :data="filteredPapers" v-else stripe>',
    '<el-table :data="filteredPapers" v-else stripe v-loading="listLoading">',
    "Library 表格")
text = replace_once(text,
    '<div v-if="filteredPapers.length === 0" class="empty">',
    '<div v-if="!listLoading && filteredPapers.length === 0" class="empty">',
    "Library 空状态")
if not any("Library.vue" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK Library.vue")
else:
    print("  SKIP Library.vue")

# Comparison.vue
p = PUB / "frontend" / "src" / "views" / "Comparison.vue"
text = p.read_text(encoding="utf-8")
text = replace_once(text,
    "const loadPapers = async () => {\n  try {",
    "const papersLoading = ref(false)\nconst historyLoading = ref(false)\n\nconst loadPapers = async () => {\n  papersLoading.value = true\n  try {",
    "Comparison loadPapers")
text = replace_once(text,
    "    ElMessage.error(t('comparison.loadFailed', { msg: error.message }))\n  }\n}",
    "    ElMessage.error(t('comparison.loadFailed', { msg: error.message }))\n  } finally {\n    papersLoading.value = false\n  }\n}",
    "Comparison loadPapers 尾")
text = replace_once(text,
    "const loadHistory = async () => {\n  try {",
    "const loadHistory = async () => {\n  historyLoading.value = true\n  try {",
    "Comparison loadHistory 头")
text = replace_once(text,
    "    ElMessage.error(t('comparison.loadHistoryFailed', { msg: error.message }))\n  }\n}",
    "    ElMessage.error(t('comparison.loadHistoryFailed', { msg: error.message }))\n  } finally {\n    historyLoading.value = false\n  }\n}",
    "Comparison loadHistory 尾")
text = replace_once(text,
    '<el-card>\n      <template #header>\n        <div style="display: flex; justify-content: space-between; align-items: center">\n          <span>{{ $t(\'comparison.selectPapers\', { max: maxPapersPerComparison }) }}</span>',
    '<el-card v-loading="papersLoading">\n      <template #header>\n        <div style="display: flex; justify-content: space-between; align-items: center">\n          <span>{{ $t(\'comparison.selectPapers\', { max: maxPapersPerComparison }) }}</span>',
    "Comparison 论文卡")
text = replace_once(text,
    '<el-empty v-if="filteredPapers.length === 0"',
    '<el-empty v-if="!papersLoading && filteredPapers.length === 0"',
    "Comparison 空状态")
text = replace_once(text,
    '<el-card style="margin-top: 16px">\n      <template #header>{{ $t(\'comparison.history\') }}</template>\n      <div v-if="historyList.length === 0" class="placeholder">',
    '<el-card v-loading="historyLoading" style="margin-top: 16px">\n      <template #header>{{ $t(\'comparison.history\') }}</template>\n      <div v-if="!historyLoading && historyList.length === 0" class="placeholder">',
    "Comparison 历史卡")
if not any("Comparison.vue" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK Comparison.vue")
else:
    print("  SKIP Comparison.vue")

# Chat.vue
p = PUB / "frontend" / "src" / "views" / "Chat.vue"
text = p.read_text(encoding="utf-8")
text = replace_once(text,
    "const loadSessions = async () => {\n  try {",
    "const sessionsLoading = ref(false)\n\nconst loadSessions = async () => {\n  sessionsLoading.value = true\n  try {",
    "Chat loadSessions")
text = replace_once(text,
    "  } catch {\n    sessions.value = []\n  }\n}",
    "  } catch {\n    sessions.value = []\n  } finally {\n    sessionsLoading.value = false\n  }\n}",
    "Chat loadSessions 尾")
text = replace_once(text,
    '<div class="session-list">',
    '<div class="session-list" v-loading="sessionsLoading">',
    "Chat 会话列表")
if not any("Chat.vue" in f for f in fails):
    p.write_text(text, encoding="utf-8", newline="\n")
    print("  OK Chat.vue")
else:
    print("  SKIP Chat.vue")

print()
if fails:
    print(f"共 {len(fails)} 处失败：")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("PHASE ALL OK")
