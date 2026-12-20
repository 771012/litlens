# 领域包（Domain Pack）

领域包把「换个垂直领域」从**改代码**降级为**加目录**。

抽取 schema、反幻觉规则、分块参数、对比维度、全部 prompt 都由
`domains/<name>/` 下的数据文件描述，Python 侧只保留加载与渲染逻辑。
换领域 = 复制一个目录、改 JSON 和 Markdown、设置一个环境变量。

```
domains/
├── ai-papers/          # 默认领域包：AI / 机器学习论文
├── legal-cases/        # 示例领域包：法学判例
└── <your-domain>/
```

---

## 1. 目录结构

```
domains/<name>/
├── domain.json          # 元数据 + 分块参数 + 对比维度 + 反幻觉规则
├── schema.json          # 结构化抽取字段（分类 -> 字段 -> 字段说明）
├── prompts/
│   ├── extraction.<lang>.md    # 必填，含 {{SCHEMA}} 占位符
│   ├── column.<lang>.md        # 必填，含 {{DIMENSIONS}} / {{COLUMN_SKELETON}}
│   ├── analysis.<lang>.md      # 必填
│   └── profile.<lang>.md       # 必填
└── eval_cases.jsonl     # 可选，每行一个 JSON
```

`<name>` 只允许小写字母、数字、点、下划线、连字符，且以字母或数字开头。

---

## 2. 快速开始

```bash
# 1. 复制模板
cp -r domains/ai-papers domains/my-domain

# 2. 改 domain.json / schema.json / prompts/*.md

# 3. 校验
python -m src.domains validate my-domain

# 4. 查看渲染后的 prompt
python -m src.domains prompt my-domain extraction zh

# 5. 启用
export DOMAIN_PACK=my-domain
```

> 环境变量必须在进程启动前设置（模块加载时读取一次）。

---

## 3. `domain.json` 字段说明

| 字段 | 必填 | 说明 |
|---|---|---|
| `name` | 否 | 领域包名，缺省取目录名 |
| `version` | 否 | 语义化版本，缺省 `0.0.0` |
| `display_name` | 否 | `{"zh": "...", "en": "..."}`，用于展示 |
| `description` | 否 | 同上 |
| `default_lang` | 否 | 默认语言，缺省 `zh` |
| `supported_langs` | 否 | 支持的语言列表，缺省 `[default_lang]` |
| `chunking` | 是 | 见下方「分块参数」 |
| `comparison_queries` | 是 | 多篇对比时的检索主题（列表） |
| `table_dimensions` | 是 | 对比表格维度，`{lang: [维度, ...]}` |
| `hallucination_patterns` | 是 | 该领域 LLM 常见套话，命中即判定幻觉 |
| `min_english_terms` | 否 | 英文术语未命中阈值，缺省 `3` |
| `not_mentioned` | 是 | 抽取结果缺失时的占位文案，`{lang: "..."}` |
| `column_not_mentioned` | 否 | 表格单元格缺失文案，缺省回退到 `not_mentioned` |
| `prompts` | 是 | prompt 文件路径，见下方 |
| `eval_cases` | 否 | 评测用例文件名，缺省 `eval_cases.jsonl` |

### 分块参数（`chunking`）

| 键 | 说明 |
|---|---|
| `markers` | 章节锚点（小写），命中即开新分块。如 `["abstract", "introduction"]` |
| `high_value_keywords` | 选段打分的高价值关键词 |
| `max_chunks` | 单篇最多送多少块 |
| `chunk_size` / `overlap` | 单块字符数与重叠 |
| `short_paper_threshold` | 低于此长度走「快速路径」（单次 LLM 调用） |
| `max_workers` | 并行抽取线程数 |

### `prompts` 的两种写法

单语（全部回退到 `default_lang`）：

```json
"prompts": {
  "extraction": "prompts/extraction.zh.md",
  "column": "prompts/column.zh.md",
  "analysis": "prompts/analysis.zh.md",
  "profile": "prompts/profile.zh.md"
}
```

多语：

```json
"prompts": {
  "extraction": { "zh": "prompts/extraction.zh.md", "en": "prompts/extraction.en.md" },
  "column":     { "zh": "prompts/column.zh.md",     "en": "prompts/column.en.md" },
  "analysis":   { "zh": "prompts/analysis.zh.md",   "en": "prompts/analysis.en.md" },
  "profile":    { "zh": "prompts/profile.zh.md",    "en": "prompts/profile.en.md" }
}
```

请求的语言找不到时回退到 `default_lang`，再找不到才报错。

---

## 4. `schema.json`

两层结构：**分类 → 字段 → 字段说明**。字段说明会原样拼进抽取 prompt。

```json
{
  "基础信息": {
    "title": "论文的完整英文标题（从文本最开头的第一行提取）",
    "authors": "作者列表（优先识别 Abstract 之前的作者行）"
  },
  "核心技术": {
    "model_architecture": "模型架构创新点（从原文方法部分提取）"
  }
}
```

约定：

- **字段键名必须稳定**，它同时是 JSON 输出的 key、前端展示的 key、缓存的 key。
- `基础信息 / title / authors / year` 是**系统约定字段**：命中时会用 PDF 元数据回填，
  并从 LLM 抽取结果中排除。自定义领域包可以不用这三个名字。
- 字段说明里写清「从原文哪一部分提取」，能显著降低幻觉率。

---

## 5. Prompt 占位符

| 文件 | 占位符 | 渲染为 |
|---|---|---|
| `extraction.<lang>.md` | `{{SCHEMA}}` | `schema.json` 的 JSON 文本（缩进 4） |
| `column.<lang>.md` | `{{DIMENSIONS}}` | 编号维度列表（`1. xxx`） |
| `column.<lang>.md` | `{{COLUMN_SKELETON}}` | 维度骨架（`### xxx\n<内容>`） |
| `analysis.<lang>.md` | 无 | 原样使用 |
| `profile.<lang>.md` | 无 | 原样使用 |

> 用 `{{NAME}}` 而不是 `{name}`，是为了不和 prompt 里的字面花括号
> （JSON 示例、Markdown 代码块）冲突。渲染用简单字符串替换，不做 `.format()`。

---

## 6. 写一个高质量领域包的检查清单

反幻觉是这套系统的核心卖点，领域包必须延续它：

- [ ] `extraction` prompt 明确写了「仅提取原文明确出现的信息」「未提及就标注」
- [ ] `hallucination_patterns` 填的是**该领域 LLM 的典型套话**（不是通用套话）
- [ ] `table_dimensions` 的每一项都能从单篇文档里抽出来（对比表才填得满）
- [ ] `comparison_queries` 覆盖了「方法 / 数据 / 结果 / 局限」四类，否则检索会漏
- [ ] `chunking.markers` 用该领域文档的真实章节标题
- [ ] 跑过 `python -m src.domains validate <name>` 且无告警

---

## 7. 参考实现

- `domains/ai-papers/` —— 完整双语领域包（论文）
- `domains/legal-cases/` —— 单语领域包（裁判文书），演示「法条原样保留」这类领域专属约束

两个领域包的 schema、prompt、维度**完全独立**，
`tests/test_domain_pack.py` 会校验这一点。
