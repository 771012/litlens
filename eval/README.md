# 评测模块 (Evaluation Module)

AI 生成内容可信度评估系统 —— 让你的客户对 AI 输出质量放心买单。

## 设计理念

采用 **LLM-as-Judge** 方案：用一个高能力 LLM 作为"评审专家"，对 AI 生成的各类内容进行多维度打分，输出结构化的可信度评估报告。

| 评测维度 | 评估对象 | 核心指标 |
|----------|----------|----------|
| 结构化抽取 | 论文抽取结果 | 完整性、准确性、专业性 |
| 多篇对比 | 对比报告 | 覆盖度、深度、结构性、可用性 |
| Agent 对话 | 问答回答 | 相关性、准确性、格式、学术性 |
| 一致性 | 多次抽取结果 | 核心信息一致性 |
| 幻觉检测 | AI 生成内容 | 是否存在编造/捏造信息 |

## 可信度等级

| 分数区间 | 等级 | 标识 | 说明 |
|----------|------|------|------|
| 4.5 - 5.0 | 优秀 | 🟢 | AI 生成内容质量极高，可信赖 |
| 3.5 - 4.5 | 良好 | 🔵 | AI 生成内容质量较好，基本可信 |
| 2.5 - 3.5 | 一般 | 🟡 | AI 生成内容质量尚可，建议人工复核 |
| 1.5 - 2.5 | 较差 | 🟠 | AI 生成内容质量较低，需要仔细检查 |
| 1.0 - 1.5 | 严重不足 | 🔴 | AI 生成内容质量严重不足，不可信赖 |

## 使用方式

### 1. 单篇抽取评测

```bash
python -m eval.runner --mode extraction --paper-id <paper_id>
```

输出示例：
```
📄 评测抽取质量: Attention Is All You Need
────────────────────────────────────────────────────────────
  Completeness         5/5  █████
  Accuracy             4/5  ████░
  Professionalism      5/5  █████
  Overall              4.7/5

  可信度等级: 🟢 优秀 (AI 生成内容质量极高，可信赖)

  ✅ 优点: 抽取完整准确，核心信息覆盖全面
  ⚠️  不足: 消融实验结论描述略简
  🎯 评审置信度: 0.92
```

### 2. 批量评测所有论文

```bash
python -m eval.runner --mode all-extractions
```

### 3. 对比报告评测

```bash
python -m eval.runner --mode comparison --comparison-id <comparison_id>
```

### 4. 一致性测试

对同一论文执行多次抽取，检查结果的稳定性：

```bash
python -m eval.runner --mode consistency --paper-id <paper_id> --runs 3
```

### 5. 对话质量评测

```bash
python -m eval.runner --mode chat --session-id <session_id>
```

### 6. 幻觉检测

检查 AI 生成内容是否包含编造信息：

```bash
python -m eval.runner --mode hallucination --paper-id <paper_id>
python -m eval.runner --mode hallucination --paper-id <paper_id> --session-id <session_id>
```

### 7. JSON 输出（适合程序消费）

```bash
python -m eval.runner --mode all-extractions --json > eval_results.json
```

### 8. 可溯源校验（不依赖人工标注的抽取准确性验证）

验证抽取 prompt 承诺的契约：「每个字段的值必须在论文原文中找到对应文字」。
不需要使用者懂论文——判定的是「原文里有没有这句话」，不是领域事实真伪。

```bash
# 确定性判定 + LLM 复核（默认）
python -m eval.runner --mode grounding --paper-id <paper_id>

# 仅确定性判定（零 LLM 成本，离线可用）
python -m eval.runner --mode grounding --paper-id <paper_id> --no-llm
```

判定分三级：
- **exact/list/terms**：原文精确出现，或枚举型字段（数据集/指标/基线）的英文术语全部在原文中找到
- **missing_terms**：值中的英文术语在原文中缺失 → 疑似编造（可靠幻觉信号，无需 LLM）
- **llm**：散文/纯中文翻译值，由独立 LLM 依据聚焦上下文做语义复核，输出支持率与逐字段理由

每个有原文依据的字段还会标注**来源章节**（header/abstract/introduction/method/experiments/
limitations/future work 等），并对照「字段 → 期望章节」映射（`eval/grounding.py` 的
`FIELD_EXPECTED_SECTIONS`）给出三态结论：
- ✅ 在预期章节找到 → 强支持
- ⚠️ 在原文找到但章节不符 → 弱支持（列入 `off_section_fields`，值得人工复核）
- ❌ 找不到 → 无依据

这能识别「值虽然存在但出现在错误位置」的情况（例如数据集名只在 References 出现、
标题被拼进摘要等）。

LLM 复核的上下文也按字段期望章节定向截取（如 `optimization_direction` → Future Work/
Conclusion 章节），避免抽样窗口漏掉论文中后部的章节内容造成假阴性。

### 9. 跨模型一致性校验（不依赖人工标注）

用多个独立 LLM（默认 qwen-plus 抽取 vs 默认模型）对同一篇论文分别抽取，比对 16 个字段。
多模型独立一致是高置信信号；不一致字段就是需要人工精读的少数派。

```bash
python -m eval.runner --mode crosscheck --paper-id <paper_id>
```

### 程序化金标回归集

不存人工标注的答案，改存「固定输入 + 自动判定」：
可溯源校验和跨模型校验每次跑都会输出支持率/一致率，可保存为 baseline，
之后改动抽取 prompt、切换模型、调整 JSON 模式时重跑对比，漂移即红——
这是对 LLM-as-Judge 评测本身的一致性回归保护，也顺带覆盖幻觉检测。

## API 端点

评测功能也已集成到后端 API：

| 方法 | 路径 | 描述 |
|------|------|------|
| POST | /api/eval/evaluate | 执行单项评测 |
| POST | /api/eval/batch | 批量评测所有论文 |
| GET | /api/eval/results | 查询评测结果历史 |
| GET | /api/eval/summary | 获取评测概览统计 |

### 请求示例

```json
POST /api/eval/evaluate
{
    "eval_type": "extraction",
    "target_id": "paper-id-here"
}
```

```json
POST /api/eval/evaluate
{
    "eval_type": "hallucination",
    "target_id": "paper-id-here",
    "session_id": "optional-session-id"
}
```

## 模块结构

```
eval/
  __init__.py      # 模块导出
  prompts.py       # 评测 Prompt 模板 + 可信度等级定义
  judges.py        # LLM-as-Judge 评审实现
  runner.py        # CLI 命令行工具
  README.md        # 本文档
```

## 评分机制

- **评分范围**: 1-5 分
- **加权平均**: 每个维度有独立权重，overall 为加权平均分
- **可信度等级**: 根据 overall 分数自动映射到 5 个等级
- **评审置信度**: Judge LLM 对自身评分结果的信心 (0.0-1.0)
- **结果持久化**: 评测结果自动保存到 SQLite，支持历史查询和统计

## 调优建议

### 提升评测精度

- **评审模型**: 建议使用比业务模型更高能力的模型（如 qwen-max）
- **低温采样**: Judge 调用使用 temperature=0.1，确保评分稳定
- **多轮验证**: 对关键论文使用一致性测试（--runs 5）

### 基线对比

```bash
# 生成基线评测数据
python -m eval.runner --mode all-extractions --json > baseline.json

# 修改 prompt 后重新评测
python -m eval.runner --mode all-extractions --json > new_results.json

# 对比差异
python -c "
import json
baseline = json.load(open('baseline.json'))
new = json.load(open('new_results.json'))
for b, n in zip(baseline, new):
    diff = n.get('overall', 0) - b.get('overall', 0)
    title = b.get('paper_title', 'unknown')[:40]
    print(f'{title:40s} {b.get(\"overall\", 0):.1f} -> {n.get(\"overall\", 0):.1f} ({diff:+.1f})')
"
```
