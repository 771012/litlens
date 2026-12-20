# -*- coding: utf-8 -*-
"""评测 Prompt 模板 —— AI 生成内容可信度评估"""

# ── 1. 结构化抽取评测 ──────────────────────────────────────────
EXTRACTION_JUDGE_PROMPT = """你是一位学术论文分析质量评审专家。
请对以下 AI 生成的论文结构化抽取结果进行评分（1-5分）。

评分维度及权重：
1. 完整性（completeness，权重 0.35）：是否覆盖了论文的核心信息（模型架构、数据集、指标、基线、消融实验、局限性等）
2. 准确性（accuracy，权重 0.35）：抽取内容是否忠实于原文，是否有明显错误或误解，关键数据是否与原文一致
3. 专业性（professionalism，权重 0.30）：表述是否符合学术规范，是否简洁明了，术语使用是否准确

论文标题：{paper_title}

抽取结果：
{extraction_result}

请严格按以下 JSON 格式输出评分结果：
{{
    "completeness": 分数(1-5),
    "accuracy": 分数(1-5),
    "professionalism": 分数(1-5),
    "overall": 加权平均分(保留一位小数),
    "confidence": 你对评分结果本身的信心(0.0-1.0),
    "strengths": "优点总结（一句话）",
    "weaknesses": "不足总结（一句话）",
    "details": "逐字段检查发现的具体问题（可选，一句话）"
}}

只输出 JSON，不要其他内容。"""


# ── 2. 多篇对比评测 ────────────────────────────────────────────
COMPARISON_JUDGE_PROMPT = """你是一位学术对比分析质量评审专家。
请对以下 AI 生成的多篇论文对比报告进行评分（1-5分）。

评分维度及权重：
1. 覆盖度（coverage，权重 0.20）：是否覆盖了所有参与对比的论文，各维度是否完整
2. 深度（depth，权重 0.30）：分析是否有洞察，是否只是简单罗列堆砌，能否指出本质差异
3. 结构性（structure，权重 0.20）：是否包含表格、共识、差异、Research Gap 等必要模块
4. 可用性（actionability，权重 0.30）：Research Gap 和创新方向是否具体、可操作，能否指导后续研究

对比论文数量：{paper_count}

对比报告：
{comparison_report}

请严格按以下 JSON 格式输出评分结果：
{{
    "coverage": 分数(1-5),
    "depth": 分数(1-5),
    "structure": 分数(1-5),
    "actionability": 分数(1-5),
    "overall": 加权平均分(保留一位小数),
    "confidence": 你对评分结果本身的信心(0.0-1.0),
    "strengths": "优点总结（一句话）",
    "weaknesses": "不足总结（一句话）"
}}

只输出 JSON，不要其他内容。"""


# ── 3. 对话回答评测 ────────────────────────────────────────────
CHAT_JUDGE_PROMPT = """你是一位对话质量评审专家，专注于学术问答场景。
请对以下 AI 生成的对话回答进行评分（1-5分）。

评分维度及权重：
1. 相关性（relevance，权重 0.30）：回答是否切中用户问题，是否跑题
2. 准确性（accuracy，权重 0.35）：提到的论文内容是否与抽取结果一致，是否有编造或幻觉
3. 格式质量（format，权重 0.15）：Markdown 结构是否正确，是否易于阅读
4. 学术性（academic，权重 0.20）：表述是否专业、有据可依，引用是否准确

用户问题：{user_query}

AI 回答：
{ai_response}

请严格按以下 JSON 格式输出评分结果：
{{
    "relevance": 分数(1-5),
    "accuracy": 分数(1-5),
    "format": 分数(1-5),
    "academic": 分数(1-5),
    "overall": 加权平均分(保留一位小数),
    "confidence": 你对评分结果本身的信心(0.0-1.0),
    "strengths": "优点总结（一句话）",
    "weaknesses": "不足总结（一句话）"
}}

只输出 JSON，不要其他内容。"""


# ── 4. 一致性评测 ──────────────────────────────────────────────
CONSISTENCY_PROMPT = """你是一位一致性检查专家。
请检查以下两次抽取结果的一致性（相同论文的不同抽取）。

需要重点检查：
- 关键数值（指标、参数量等）是否一致
- 模型名称、数据集名称是否一致
- 核心结论是否一致
- 允许表述上的微小差异，但核心信息必须一致

第一次抽取：
{extraction_1}

第二次抽取：
{extraction_2}

请严格按以下 JSON 格式输出一致性评分（1-5分）：
{{
    "consistency": 分数(1-5),
    "confidence": 你对评分结果本身的信心(0.0-1.0),
    "agreements": "一致的字段列表",
    "discrepancies": "不一致的字段列表及差异描述"
}}

只输出 JSON，不要其他内容。"""


# ── 5. 幻觉检测评测 ────────────────────────────────────────────
HALLUCINATION_PROMPT = """你是一位学术内容真实性检查专家。
请检查以下 AI 生成内容中是否存在幻觉（hallucination）—— 即编造、捏造或无中生有的信息。

检查要点：
1. 是否捏造了论文中不存在的实验数据或指标
2. 是否虚构了不存在的模型、方法或数据集
3. 是否对论文观点进行了过度推断或曲解
4. 是否将不同论文的内容张冠李戴

论文标题：{paper_title}
论文抽取数据：{extraction_data}
待检查的 AI 生成内容：
{ai_content}

请严格按以下 JSON 格式输出：
{{
    "hallucination_score": 分数(1-5，5=完全真实无幻觉，1=大量幻觉),
    "confidence": 你对评分结果本身的信心(0.0-1.0),
    "hallucination_items": "具体发现的幻觉项列表（如无则为空数组）",
    "verdict": "总结判断（一句话）"
}}

只输出 JSON，不要其他内容。"""


# ── 可信度等级定义 ──────────────────────────────────────────────
TRUSTWORTHINESS_LEVELS = {
    (4.5, 5.0): {"level": "excellent", "label": "优秀", "emoji": "🟢", "description": "AI 生成内容质量极高，可信赖"},
    (3.5, 4.5): {"level": "good", "label": "良好", "emoji": "🔵", "description": "AI 生成内容质量较好，基本可信"},
    (2.5, 3.5): {"level": "acceptable", "label": "一般", "emoji": "🟡", "description": "AI 生成内容质量尚可，建议人工复核"},
    (1.5, 2.5): {"level": "poor", "label": "较差", "emoji": "🟠", "description": "AI 生成内容质量较低，需要仔细检查"},
    (1.0, 1.5): {"level": "critical", "label": "严重不足", "emoji": "🔴", "description": "AI 生成内容质量严重不足，不可信赖"},
}


def get_trustworthiness_level(score: float) -> dict:
    """根据分数返回可信度等级"""
    for (low, high), info in TRUSTWORTHINESS_LEVELS.items():
        if low <= score < high:
            return {**info, "score": score}
    # score == 5.0
    return {**list(TRUSTWORTHINESS_LEVELS.values())[0], "score": score}
