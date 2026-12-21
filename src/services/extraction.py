# -*- coding: utf-8 -*-
"""轻量级论文元数据提取服务

结构化提取已弃用，本模块仅提取基础元数据（标题/作者/年份/摘要）。
上传论文时自动完成，无需手动触发。
"""
import re
import logging
import time
import uuid
from pathlib import Path

from src.services.pdf_parser import extract_pdf_metadata, extract_text_from_pdf
from src.services.database import (
    get_extraction,
    get_paper_by_id,
    save_extraction,
    get_template_schema,
    get_template,
)
from src.services.llm_client import chat_completion
from src.agents.extraction_agent import run_extraction, _parse_json_response, EXTRACTION_RESPONSE_FORMAT

logger = logging.getLogger(__name__)

# 抽取结果中表示"原文未提及"的占位值；兼容历史英文模式落库的 "Not mentioned"
EMPTY_PLACEHOLDERS = ("", "未提及", "Not mentioned")


def is_empty_value(value) -> bool:
    """判断抽取字段值是否为空占位（None / 空值 / 未提及 / Not mentioned）"""
    if not value:
        return True
    return str(value).strip() in EMPTY_PLACEHOLDERS


METADATA_PROMPT = """你是一位论文元数据提取专家。请从以下论文文本的开头部分提取基础信息，以JSON格式输出。

要求：
1. 只提取明确出现的信息，不确定的标注"未提及"
2. 不要推断或编造任何内容
3. year 应为四位数年份

输出格式：
{
    "title": "论文完整标题",
    "authors": "作者列表（逗号分隔；优先提取 Abstract 之前的作者行，若没有 Abstract 则取 Introduction 之前的作者行）",
    "year": "发表年份",
    "abstract": "论文摘要（前200字）",
    "task_direction": "研究方向/任务类型（如：语言模型训练、计算机视觉等）"
}"""


def extract_paper_metadata(filepath: str) -> dict:
    """提取论文基础元数据（快速，单次LLM调用）

    Args:
        filepath: PDF 文件路径

    Returns:
        基础元数据字典
    """
    start_time = time.time()

    metadata = {}
    try:
        pdf_meta = extract_pdf_metadata(filepath)
        if pdf_meta.get("title"):
            metadata["title"] = pdf_meta["title"].strip()
        if pdf_meta.get("author"):
            metadata["authors"] = pdf_meta["author"].strip()
    except Exception as e:
        logger.warning(f"PDF metadata extraction failed: {e}")

    try:
        first_page_text = extract_text_from_pdf(filepath, max_pages=2)
        truncated = first_page_text[:3000]

        messages = [
            {"role": "system", "content": METADATA_PROMPT},
            {"role": "user", "content": f"请提取以下论文的元数据：\n\n{truncated}"},
        ]

        response = chat_completion(
            messages, temperature=0.1, flow="extraction",
            response_format=EXTRACTION_RESPONSE_FORMAT,
        )

        try:
            llm_data = _parse_json_response(response)
        except ValueError:
            llm_data = {}

        for key in ["title", "authors", "year", "abstract", "task_direction"]:
            if key not in metadata or not metadata[key]:
                val = llm_data.get(key, "")
                if not is_empty_value(val):
                    metadata[key] = val

    except Exception as e:
        logger.warning(f"LLM metadata extraction failed: {e}")

    metadata.setdefault("title", Path(filepath).stem)
    metadata.setdefault("authors", "")
    metadata.setdefault("year", "")
    metadata.setdefault("abstract", "")
    metadata.setdefault("task_direction", "")

    elapsed = time.time() - start_time
    logger.info(f"Metadata extraction complete in {elapsed:.1f}s: {metadata.get('title')}")

    return metadata


def run_structured_extraction(paper_id: str, template_id: int = None, user_id: str = None) -> dict:
    """全量结构化抽取：title/authors/year 由 PDF 元数据注入，其余字段由 qwen 抽取并落库

    输出语言固定为中文（专有名词保留英文原文），不再跟随界面语言。
    """
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise ValueError(f"论文不存在: {paper_id}")

    pdf_meta = extract_pdf_metadata(paper["filepath"])
    known_fields = {
        "title": (pdf_meta.get("title") or "").strip(),
        "authors": (pdf_meta.get("author") or "").strip(),
        "year": (pdf_meta.get("year") or "").strip(),
    }

    paper_text = extract_text_from_pdf(paper["filepath"])
    # 系统模板绑定领域包（domain 列指向 domains/<name>/）：
    # 抽取时使用该领域自己的 prompt 与字段结构；
    # 自定义模板（无 domain）仍走 schema 派生路径。
    domain_name = None
    schema = None
    if template_id:
        template = get_template(template_id, user_id)
        domain_name = (template or {}).get("domain") or None
        if not domain_name:
            schema = get_template_schema(template_id, user_id) or None
    result = run_extraction(
        paper_text, known_fields=known_fields, schema=schema, domain_name=domain_name
    )
    extraction_result = result.get("extraction_result", {})
    extraction_error = result.get("extraction_error", True)

    save_extraction(paper_id, str(uuid.uuid4()), extraction_result)

    return {
        "extraction_result": extraction_result,
        "extraction_error": extraction_error,
        "known_fields": known_fields,
    }


def get_cached_extraction(paper_id: str) -> dict | None:
    """获取已缓存的抽取结果（兼容旧数据）"""
    return get_extraction(paper_id)
