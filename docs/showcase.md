# AI 文献对比 Agent — 亮点展示 🚀

> **为 AI/ML 方向学生与研究者打造的一站式论文精读 · 对比 · 对话平台**
> 别人给你一堆 AI 生成的文字；我们给你的，是一条条**可追溯到原文的证据链**。

---

## 一句话卖点

**「反幻觉抽取」+「RAG 引用溯源」+「Research Gap 挖掘」+「多论文 Agent 对话」+「中英双语」——读论文、找空白、追依据，一个平台全搞定。**

---

## ✨ 最精彩的五件事

### 1. 反幻觉抽取引擎：宁可「未提及」，绝不编造

结构化抽取不是简单地把论文丢给大模型，而是跑一条 **LangGraph 多阶段流水线**：

```
解析分块 → 8 个关键块并行抽取 → 跨块去重合并 → 反幻觉校验
```

- 4 线程并行抽取，长论文也能快速出结果
- 提示词内置「三条铁律」：**只提取原文明确出现的信息；未提及就标「未提及」；严禁推断、补充、编造**
- 内置**幻觉过滤器**：自动识别并剔除 LLM 最爱编的 AI 伦理套话（性别偏见、负责任地使用……这类「正确的废话」）
- 一个字段只在某一块被提到 → **保守保留**，再统一过滤，宁可少填也不乱填

> 结果：你看到的每一个字段，理论上都能在原文里找到出处。

### 2. RAG 驱动的多篇横向对比：每一句都有引用编号

对比不是把几篇论文拼在一起念，而是**逐篇检索原文片段**，再生成标准 Markdown 对比表格：

- 每篇论文按「研究任务 / 模型架构 / 实验数据 / 基线对比 / 局限性」5 组语义查询检索
- 每个检索片段自动编号：`[A1]`、`[B3]`……结构化字段带 `-S` 后缀：`[A-S1]`
- **报告里每一句关键结论，后面都跟着能点回去的来源编号**

> 谁说的、在哪说的、原文怎么说的——一目了然。

### 3. Research Gap 挖掘：不止「对比」，更帮你看「空白」

对比表格只是第一步。系统还会基于多篇论文的共识与差异，自动生成深度分析报告：

- **共识观点 / 方案差异 / 效果优劣 / 适用场景**
- **未解决的问题 / 潜在创新方向** ——直接指向「这篇领域还缺什么」，为选题提供弹药

### 4. 多论文 Agent 对话：带着几篇论文连续追问

把多篇论文拖进对话，用自然语言连续追问：

- 严格基于检索到的原文回答，**引用具体 chunk 让用户可溯源**
- 上下文保持，可以「先问 A 的方法，再追问它和 B 的差异」
- 检索不足时**明确告诉你哪些部分缺乏论文依据**，不硬编

### 5. 中英双语：一键切换，从界面到结论全跟随

右上角一键切换 中文 / EN：

- 界面文案、组件、页面标题全部跟随
- **后端错误消息**按语言返回
- **LLM 新生成**的抽取结果、对比报告、对话内容也按当前语言输出
- 选择持久化，刷新不丢

---

## 技术底气

| 模块 | 方案 |
|---|---|
| 前端 | Vue 3 + Element Plus + Vite，`vue-i18n` 双语 |
| 后端 | FastAPI，速率限制 + 配额 + 用量看板 + 升级申请 |
| 抽取/对比/对话 | LangGraph 工作流 + 反幻觉 Prompt 工程 |
| 检索 | ChromaDB 向量库（本地私有） |
| 评测 | 5 维 AI 可信度评测：抽取/对比/对话/一致性/幻觉 |
| 部署 | 单端口托管前后端，支持 Docker，数据全留在本地 |

**LLM 兼容**：通义千问 / DeepSeek / Kimi / OpenAI / 豆包（对比链路）都可接入。

---

## 适合谁用

- 🎓 **本科生 / 研究生**：写文献综述、开题选题、组会汇报——批量精读、横向对比、找研究空白
- 🔬 **科研人员 / 算法工程师**：快速对齐领域 baseline、梳理模型演进
- 📚 **论文写作前**：用带引用的对比报告当草稿素材

---

## 快速体验

```bash
cd frontend && npm run build && cd ..
uvicorn backend.main:app --host 0.0.0.0 --port 8000
# 打开 http://localhost:8000 ，右上角一键切换中英文
```

数据、向量库、日志全部落在本地 `data/`，**你的文献库永远是私有的**。

---

### English Summary

**AI Literature Compare Agent** — a one-stop platform for AI/ML students & researchers:

- **Anti-hallucination extraction**: every field is sourced from the original paper, "Not mentioned" over fabrication.
- **Citation-grounded comparison**: RAG-driven tables & reports with traceable `[A1]` / `[A-S1]` citations.
- **Research Gap mining**: surfaces unresolved problems & potential innovation directions.
- **Multi-paper Agent chat**: continuous, citation-aware Q&A across several papers.
- **Bilingual UI**: instant 中文/EN switching across UI, backend errors, and LLM output.
- **Private by default**: local ChromaDB + SQLite, Docker ready.

---

English version: [showcase.en.md](./showcase.en.md)
