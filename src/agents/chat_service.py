# -*- coding: utf-8 -*-
"""RAG 对话服务 — 向量检索 + 结构化抽取摘要

基于 ChromaDB 向量检索（全文原文）与结构化抽取摘要共同构建上下文，
不强制依赖抽取结果；未抽取的论文仍可通过全文检索回答。
"""
import logging
from typing import List

from src.config import (
    CHAT_MAX_HISTORY_MESSAGES,
    CHAT_MAX_CHUNKS_PER_PAPER,
    CHAT_CONTEXT_MAX_CHARS,
)
from src.services.database import get_extraction, get_paper_by_id
from src.services.extraction import is_empty_value
from src.services.vector_store import search_papers

logger = logging.getLogger(__name__)


def _render_extraction(data) -> str:
    """将结构化抽取结果渲染为可读摘要文本；无可读内容返回空串。"""
    if not isinstance(data, dict):
        return ""
    lines = []
    for section, fields in data.items():
        if not isinstance(fields, dict):
            continue
        for key, value in fields.items():
            if is_empty_value(value):
                continue
            text = str(value).strip()
            lines.append(f"- {section} / {key}: {text}")
    return "\n".join(lines)


def build_chat_context(
    paper_ids: List[str],
    query: str,
    user_id: str = "",
    max_chunks_per_paper: int = None,
) -> str:
    """从向量库检索论文原文 + 结构化抽取摘要，构建上下文

    Args:
        paper_ids: 论文ID列表
        query: 用户查询
        max_chunks_per_paper: 每篇论文检索的最大chunk数

    Returns:
        拼接后的上下文文本
    """
    if max_chunks_per_paper is None:
        max_chunks_per_paper = CHAT_MAX_CHUNKS_PER_PAPER

    context_parts = []

    for paper_id in paper_ids:
        paper = get_paper_by_id(paper_id)
        paper_label = paper["title"] if paper else paper_id[:8]

        # 结构化抽取摘要（可选增强层，失败不阻断主流程）
        extraction_summary = ""
        try:
            extraction = get_extraction(paper_id)
            if extraction:
                extraction_summary = _render_extraction(extraction)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chat extraction summary failed for %s: %s", paper_id, exc)

        search_results = search_papers(
            query=query,
            user_id=user_id,
            paper_id_filter=paper_id,
            top_k=max_chunks_per_paper,
        )

        paper_parts = []
        if extraction_summary:
            paper_parts.append("[结构化抽取摘要]\n" + extraction_summary)

        if search_results:
            chunks_text = []
            for i, result in enumerate(search_results, 1):
                chunk = result.get("document", "")
                chunks_text.append(f"[chunk {i}] {chunk}")
            paper_parts.append(
                "=== 论文: " + paper_label + " ===\n" + "\n".join(chunks_text)
            )
        elif not extraction_summary:
            paper_parts.append(
                "=== 论文: " + paper_label + " ===\n[未检索到相关内容]"
            )

        context_parts.append("\n\n".join(paper_parts))

    context = "\n\n".join(context_parts)
    if len(context) > CHAT_CONTEXT_MAX_CHARS:
        logger.info(
            "Chat context truncated from %d to %d chars",
            len(context), CHAT_CONTEXT_MAX_CHARS,
        )
        context = context[:CHAT_CONTEXT_MAX_CHARS] + "\n\n[context truncated]"
    return context


def build_chat_messages(
    paper_ids: List[str],
    user_message: str,
    chat_history: List[dict],
    lang: str = "zh",
    user_id: str = "",
) -> List[dict]:
    """构建完整的 LLM 消息列表

    Args:
        paper_ids: 关联论文ID列表
        user_message: 用户当前消息
        chat_history: 历史对话

    Returns:
        可直接发送给LLM的消息列表
    """
    messages = []

    if lang == "en":
        system_prompt = (
            "You are a professional AI/ML research assistant. Your task is to answer research "
            "questions accurately and in depth based on the paper content provided by the user. "
            "Respond in English.\n\n"
            "Core principles:\n"
            "1. Answer strictly based on the retrieved paper text and structured extraction "
            "summary; do not fabricate or infer content not explicitly stated in the papers\n"
            "2. If the retrieved content is insufficient, clearly tell the user which parts lack "
            "paper evidence\n"
            "3. Cite specific chunk sources (e.g. [chunk 1]) so the user can trace the evidence\n"
            "4. Organize answers in Markdown with a clear structure\n"
            "5. For multi-paper comparison questions, analyze each paper first then give a "
            "combined conclusion\n"
            "6. Maintain academic rigor and distinguish paper content from your own analysis"
        )
    else:
        system_prompt = (
            "你是一位专业的AI/机器学习领域科研助手。你的任务是基于用户提供的论文原文内容，"
            "准确、深入地回答科研问题。\n\n"
            "核心原则：\n"
            "1. 严格基于检索到的论文原文和结构化抽取摘要回答，不要编造或推断论文中未明确提及的内容\n"
            "2. 如果检索内容不足以回答问题，明确告知用户哪些部分缺乏论文依据\n"
            "3. 回答时引用具体的chunk来源（如 [chunk 1]），让用户可以追溯依据\n"
            "4. 使用 Markdown 格式组织回答，结构清晰\n"
            "5. 对于多论文对比问题，逐篇分析后给出综合结论\n"
            "6. 保持学术严谨性，区分论文原文内容和你的分析推断"
        )

    messages.append({"role": "system", "content": system_prompt})

    if paper_ids:
        context = build_chat_context(paper_ids, user_message, user_id=user_id)
        if context:
            messages.append({
                "role": "system",
                "content": (
                    ("The following are relevant excerpts retrieved from the paper vector store "
                     "and structured extraction summaries. Please answer the user question based "
                     "on these contents.\n\n" if lang == "en"
                     else "以下是从论文向量库检索到的相关原文片段与结构化抽取摘要，请基于这些内容回答用户问题。\n\n")
                    + f"{context}"
                )
            })

    if chat_history and len(chat_history) > CHAT_MAX_HISTORY_MESSAGES:
        logger.info(
            "Truncating chat history from %d to %d messages",
            len(chat_history), CHAT_MAX_HISTORY_MESSAGES,
        )
        chat_history = chat_history[-CHAT_MAX_HISTORY_MESSAGES:]

    for msg in chat_history:
        messages.append({
            "role": msg["role"],
            "content": msg["content"]
        })

    messages.append({"role": "user", "content": user_message})

    return messages
