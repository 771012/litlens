# -*- coding: utf-8 -*-
"""多篇文献 RAG 对比 Agent

基于向量检索驱动对比分析，不依赖结构化抽取结果。
流程: retrieve_chunks → generate_paper_columns → generate_analysis → format_report
表格按"每篇论文一列"生成并逐篇缓存，重叠论文的列可跨集合复用；
检索片段与档案同理按论文缓存（方案 C + 方案 D）。
支持引用标记：每个检索片段分配编号，LLM 生成内容时标注引用来源。
"""
import json
import logging
import re
import contextvars
from typing import TypedDict
from concurrent.futures import ThreadPoolExecutor, as_completed

from langgraph.graph import StateGraph, START, END

from src.config import (
    COMPARISON_MAX_CHUNKS_PER_PAPER,
    COMPARISON_COLUMN_MAX_WORKERS,
    PAPER_RETRIEVAL_CACHE_ENABLED,
    PAPER_COLUMN_CACHE_ENABLED,
    TABLE_DIMENSIONS,
    TABLE_DIMENSIONS_EN,
)
from src.domains import get_domain
from src.services.llm_client import chat_completion
from src.services.vector_store import search_papers
from src.services.database import get_paper_by_id, get_extraction
from src.services.database import (
    get_cached_paper_chunks,
    save_cached_paper_chunks,
    get_cached_paper_column,
    save_cached_paper_column,
)
from src.services.extraction import is_empty_value
from src.services.paper_profile import resolve_paper_context
from src.services.paper_signature import paper_signature
from src.services.data_flow_monitor import data_flow_monitor

logger = logging.getLogger(__name__)


class ComparisonState(TypedDict, total=False):
    paper_ids: list
    paper_titles: dict
    retrieved_chunks: dict
    context_blocks: dict
    citations: dict
    structured_profiles: dict
    structured_context: str
    structured_citations: dict
    paper_columns: dict
    table: str
    analysis: str
    final_report: str
    lang: str
    user_id: str


# 论文级材料（档案/检索片段/对比列）统一以中性标签生成，
# 拼装报告时再重写为当前集合的 A/B/C 标签，从而支持跨集合复用。
NEUTRAL_LABEL = "X"
_NEUTRAL_REF_RE = re.compile(r"\[X(-?S?\d+)\]")


def relabel_neutral_refs(text: str, label: str) -> str:
    """把论文级材料里的中性引用编号 [Xn]/[X-Sn] 重写为当前集合下的 [An]/[A-Sn]"""
    if not text or not label or label == NEUTRAL_LABEL:
        return text
    return _NEUTRAL_REF_RE.sub(lambda m: f"[{label}{m.group(1)}]", text)


def _paper_label(index: int) -> str:
    return _PAPER_LABELS[index] if index < len(_PAPER_LABELS) else f"P{index+1}"


# === 领域包（Domain Pack）===
# 对比检索主题、单列/分析 prompt 全部来自 domains/<name>/。
# 表格维度仍从 src.config 读取（其唯一来源同样指向领域包）。
_domain = get_domain()

COMPARISON_QUERIES = _domain.comparison_queries

_PAPER_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _column_system_prompt(lang: str) -> str:
    """构建单篇论文列生成的 system prompt（维度与模板均来自领域包）"""
    return _domain.column_prompt(lang)


def retrieve_chunks(state: ComparisonState) -> dict:
    """检索各论文的关键内容并按当前集合分配引用编号

    检索片段按论文内容签名缓存（方案 D）：重叠论文重复对比时跳过向量检索。
    缓存里保存的是与标签无关的片段（chunk_index/query/text/页码），
    引用编号在每次对比时按当前标签重建，因此跨集合复用不会错位。
    """
    paper_ids = state.get("paper_ids", [])
    paper_titles = state.get("paper_titles", {})
    user_id = state.get("user_id", "")
    lang = state.get("lang", "zh")
    context_blocks = {}
    all_chunks = {}
    citations = {}

    for idx, pid in enumerate(paper_ids):
        paper = get_paper_by_id(pid)
        title = paper["title"] if paper else pid[:8]
        label = _paper_label(idx)
        paper_titles[pid] = title

        signature = paper_signature(pid)
        paper_chunks = _load_paper_chunks(pid, user_id, signature)

        labeled_chunks = []
        for chunk in paper_chunks:
            citation_id = f"{label}{chunk['chunk_index']}"
            labeled_chunks.append({**chunk, "citation_id": citation_id})
            citations[citation_id] = {
                "paper_id": pid,
                "paper_title": title,
                "paper_label": label,
                "chunk_index": chunk["chunk_index"],
                "text": chunk["text"],
                "query": chunk.get("query", ""),
                "page_start": chunk.get("page_start"),
                "page_end": chunk.get("page_end"),
            }

        all_chunks[pid] = labeled_chunks
        logger.info(f"Retrieved {len(paper_chunks)} unique chunks for paper {title}")
        neutral_chunks = [
            {**chunk, "citation_id": f"{NEUTRAL_LABEL}{chunk['chunk_index']}"}
            for chunk in paper_chunks
        ]
        block_text, is_digest = resolve_paper_context(
            pid, user_id, neutral_chunks, lang=lang, signature=signature
        )
        context_blocks[pid] = {"text": block_text, "is_digest": is_digest}

    return {
        "retrieved_chunks": all_chunks,
        "paper_titles": paper_titles,
        "citations": citations,
        "context_blocks": context_blocks,
    }


def _search_paper_chunks(paper_id: str, user_id: str) -> list[dict]:
    """按固定检索主题从向量库取该论文的去重片段（与标签无关，可缓存）"""
    chunks = []
    seen_texts = set()
    for query in COMPARISON_QUERIES:
        if len(chunks) >= COMPARISON_MAX_CHUNKS_PER_PAPER:
            break
        results = search_papers(
            query=query,
            user_id=user_id,
            paper_id_filter=paper_id,
            top_k=3,
        )
        for r in results:
            doc = r.get("document", "")
            if not doc or doc in seen_texts:
                continue
            seen_texts.add(doc)
            metadata = r.get("metadata", {}) or {}
            chunks.append({
                "chunk_index": len(chunks) + 1,
                "query": query,
                "text": doc,
                "page_start": metadata.get("page_start"),
                "page_end": metadata.get("page_end"),
            })
            if len(chunks) >= COMPARISON_MAX_CHUNKS_PER_PAPER:
                break
    return chunks


def _load_paper_chunks(paper_id: str, user_id: str, signature: str) -> list[dict]:
    """读取论文级检索片段缓存，未命中则检索并落库（fail-open）"""
    if PAPER_RETRIEVAL_CACHE_ENABLED:
        try:
            cached = get_cached_paper_chunks(paper_id, user_id, signature)
        except Exception as exc:
            logger.warning(f"Paper chunk cache read skipped (fail-open): {exc}")
            cached = None
        if cached is not None:
            data_flow_monitor.record("paper_retrieval", "hit", user_id=user_id, detail=paper_id)
            return cached

    chunks = _search_paper_chunks(paper_id, user_id)
    if PAPER_RETRIEVAL_CACHE_ENABLED and chunks:
        try:
            save_cached_paper_chunks(paper_id, user_id, signature, chunks)
            data_flow_monitor.record("paper_retrieval", "miss", user_id=user_id, detail="cached")
        except Exception as exc:
            logger.warning(f"Paper chunk cache write skipped (fail-open): {exc}")
    return chunks


def _build_blocks_context(blocks: dict, paper_titles: dict) -> str:
    """按论文上下文块（档案摘要或原始片段）拼接对比上下文文本"""
    nl = chr(10)
    parts = []
    for pid, blk in blocks.items():
        title = paper_titles.get(pid, pid[:8])
        tag = "（档案摘要）" if blk.get("is_digest") else ""
        parts.append("### 论文: " + title + tag + nl + blk["text"])
    return (nl + nl + "---" + nl + nl).join(parts)


def _build_chunks_context(retrieved: dict, paper_titles: dict) -> str:
    """构建带引用编号的片段上下文文本"""
    parts = []
    for pid, chunks in retrieved.items():
        title = paper_titles.get(pid, pid[:8])
        chunk_lines = []
        for c in chunks:
            cid = c["citation_id"]
            chunk_lines.append(f"[{cid}] (检索主题: {c['query']})\n{c['text']}")
        parts.append(f"### 论文: {title}\n" + "\n\n".join(chunk_lines))
    return "\n\n---\n\n".join(parts)


def load_structured(state: ComparisonState) -> dict:
    """读取各篇结构化抽取档案并构建带引用编号的档案上下文"""
    profiles = {}
    for pid in state.get("paper_ids", []):
        extraction = get_extraction(pid)
        profiles[pid] = extraction if extraction else None

    paper_titles = state.get("paper_titles", {})
    context, structured_citations = _build_structured_citations(profiles, paper_titles)
    return {
        "structured_profiles": profiles,
        "structured_context": context,
        "structured_citations": structured_citations,
    }


def _build_structured_citations(
    profiles: dict, paper_titles: dict, label_override: str | None = None
) -> tuple:
    """构建带引用编号的结构化档案文本与其引用表

    每个非空字段分配 [X-Sn] 引用编号（X=论文标签，S 表示结构化档案字段）。
    label_override 用于生成与集合标签无关的中性材料（单篇论文列生成）。
    返回 (上下文文本, {引用编号: 引用条目})。
    """
    parts = []
    structured_citations = {}
    for idx, (pid, profile) in enumerate(profiles.items()):
        label = label_override or _paper_label(idx)
        title = paper_titles.get(pid, pid[:8])
        if not profile or profile.get("parse_error"):
            parts.append(f"### 论文: {title}\n（该篇结构化信息不完整，仅依据原文片段分析）")
            continue
        lines = []
        field_no = 0
        for section, fields in profile.items():
            if not isinstance(fields, dict):
                continue
            for key, value in fields.items():
                if not is_empty_value(value):
                    field_no += 1
                    cid = f"{label}-S{field_no}"
                    text = f"{section}/{key}: {value}"
                    lines.append(f"- [{cid}] {text}")
                    structured_citations[cid] = {
                        "type": "structured",
                        "paper_id": pid,
                        "paper_title": title,
                        "paper_label": label,
                        "chunk_index": field_no,
                        "text": text,
                        "query": section,
                        "section": section,
                        "field": key,
                        "value": str(value),
                    }
        body = "\n".join(lines) if lines else "（无有效结构化字段）"
        parts.append(f"### 论文: {title}\n{body}")
    return "\n\n---\n\n".join(parts), structured_citations


def _build_structured_context(
    profiles: dict, paper_titles: dict, label_override: str | None = None
) -> str:
    """构建每篇结构化档案的紧凑文本（无引用编号，兼容旧调用）"""
    return _build_structured_citations(profiles, paper_titles, label_override)[0]


def _dimensions(lang: str) -> list:
    return TABLE_DIMENSIONS_EN if lang == "en" else TABLE_DIMENSIONS


def _not_mentioned(lang: str) -> str:
    return _domain.column_not_mentioned(lang)


def _normalize_dimension(text: str) -> str:
    """维度名归一化：忽略 markdown 装饰、序号、空白与大小写差异"""
    s = (text or "").strip()
    s = re.sub(r"^\d+[.、)]\s*", "", s)
    s = s.strip("#*>\t _-")
    s = s.strip("*_` ")
    s = s.rstrip(":：")
    return re.sub(r"\s+", "", s).lower()


def _match_dimension_line(line: str, lookup: dict):
    """判断一行是否为维度标题；返回 (维度名, 行内内容) 或 None"""
    raw = (line or "").strip()
    if not raw:
        return None
    head = raw
    value = ""
    for sep in ("：", ":"):
        if sep in head:
            head, _, tail = head.partition(sep)
            value = tail.strip()
            break
    dim = lookup.get(_normalize_dimension(head))
    if not dim:
        return None
    return dim, value


def _extract_marked(text: str, start: str, end: str) -> str:
    """取出标记包裹的正文；标记缺失时返回原文"""
    if not text:
        return ""
    s = text.find(start)
    e = text.find(end)
    if s != -1 and e != -1 and s < e:
        return text[s + len(start):e].strip()
    return text.strip()


def _parse_column(response: str, lang: str = "zh") -> dict:
    """解析单篇论文的对比列响应（维度 → 单元格内容）

    容错：提示词回显、维度标题带行内内容、序号/加粗装饰均可解析；
    同一维度多次出现时取内容最长的一份（避免回显覆盖真实内容）。
    """
    dimensions = _dimensions(lang)
    lookup = {_normalize_dimension(d): d for d in dimensions}
    body = _extract_marked(response, "===COLUMN_START===", "===COLUMN_END===")
    buckets = {}
    current = None
    for line in (body or "").splitlines():
        matched = _match_dimension_line(line, lookup)
        if matched:
            current, inline = matched
            buckets.setdefault(current, [])
            if inline:
                buckets[current].append(inline)
        elif current:
            buckets[current].append(line)

    cells = {d: "" for d in dimensions}
    for dim, lines in buckets.items():
        text = "\n".join(lines).strip()
        if len(text) > len(cells[dim]):
            cells[dim] = text
    return cells


def _normalize_cells(cells: dict, lang: str) -> dict:
    """补齐维度并统一为字符串，保证缓存复用的列结构一致"""
    return {d: str((cells or {}).get(d, "") or "") for d in _dimensions(lang)}


def _neutral_chunks(chunks: list) -> list:
    """把片段编号改写为中性编号，用于生成与集合无关的论文级材料"""
    out = []
    for i, c in enumerate(chunks or [], 1):
        out.append({**c, "citation_id": f"{NEUTRAL_LABEL}{c.get('chunk_index') or i}"})
    return out


def _build_paper_column(
    pid: str,
    paper_titles: dict,
    blocks: dict,
    retrieved: dict,
    profiles: dict,
    lang: str,
    user_id: str,
) -> dict:
    """为单篇论文生成对比列（中性编号，便于跨集合复用）；失败返回空 dict"""
    title = paper_titles.get(pid, pid[:8])
    block = blocks.get(pid)
    if block:
        context = block["text"]
        tag = "（档案摘要）" if block.get("is_digest") else ""
    else:
        context = _build_chunks_context({pid: _neutral_chunks(retrieved.get(pid, []))}, {pid: title})
        tag = ""
    structured = _build_structured_context(
        {pid: profiles.get(pid)}, {pid: title}, label_override=NEUTRAL_LABEL
    )

    nl = chr(10)
    user_content = (
        f"## 论文 {NEUTRAL_LABEL}: {title}{tag}"
        + nl * 2
        + "## 该论文结构化档案（引用编号形如 [X-Sn]）"
        + nl * 2
        + str(structured)
        + nl * 2
        + "## 该论文原文检索片段（引用编号形如 [Xn]）"
        + nl * 2
        + str(context)
    )
    messages = [
        {"role": "system", "content": _column_system_prompt(lang)},
        {"role": "user", "content": user_content},
    ]
    try:
        response = chat_completion(
            messages, temperature=0.2, provider="comparison", flow="comparison_column"
        )
    except Exception as exc:
        logger.error(f"Paper column generation failed for {title}: {exc}")
        data_flow_monitor.record("paper_column", "error", user_id=user_id, detail=pid)
        return {}
    return _parse_column(response, lang)


def _truncate_title(title: str, limit: int = 40) -> str:
    text = (title or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _escape_cell(text: str) -> str:
    """单元格内容转义：换行转 <br>、竖线转义，避免破坏 Markdown 表格"""
    return (text or "").strip().replace("|", "\\|").replace("\n", "<br>")


def build_table_markdown(columns: dict, paper_titles: dict, lang: str = "zh") -> str:
    """按当前集合的论文顺序与标签拼装对比表格，并把中性编号重写为当前标签"""
    paper_ids = list(columns.keys())
    if not paper_ids:
        return ""
    headers = [
        f"{_paper_label(idx)}. {_truncate_title(paper_titles.get(pid, pid[:8]))}"
        for idx, pid in enumerate(paper_ids)
    ]
    lines = [
        "| 维度 | " + " | ".join(headers) + " |",
        "| --- |" + " --- |" * len(paper_ids),
    ]
    for dim in _dimensions(lang):
        row = [dim]
        for idx, pid in enumerate(paper_ids):
            cell = _escape_cell((columns.get(pid) or {}).get(dim, ""))
            cell = relabel_neutral_refs(cell, _paper_label(idx))
            row.append(cell or _not_mentioned(lang))
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def generate_paper_columns(state: ComparisonState) -> dict:
    """逐篇生成对比表格中的一列，命中论文列缓存则直接复用（方案 C）；
    未命中列并行生成（每篇一次 LLM 调用，互不依赖），缩短整体耗时。"""
    paper_ids = state.get("paper_ids", [])
    paper_titles = state.get("paper_titles", {})
    user_id = state.get("user_id", "")
    lang = state.get("lang", "zh")
    blocks = state.get("context_blocks") or {}
    retrieved = state.get("retrieved_chunks") or {}
    profiles = state.get("structured_profiles") or {}

    columns = {}
    pending = []
    for pid in paper_ids:
        signature = paper_signature(pid)
        cached = None
        if PAPER_COLUMN_CACHE_ENABLED:
            try:
                cached = get_cached_paper_column(pid, lang, signature)
            except Exception as exc:
                logger.warning(f"Paper column cache read skipped (fail-open): {exc}")
        if cached:
            columns[pid] = _normalize_cells(cached, lang)
            logger.info(f"Paper column cache hit: {pid}")
            data_flow_monitor.record("paper_column", "hit", user_id=user_id, detail=pid)
            continue
        pending.append((pid, signature))

    if pending:
        generated = _generate_columns_parallel(
            pending, paper_titles, blocks, retrieved, profiles, lang, user_id
        )
        for pid, signature in pending:
            cells = _normalize_cells(generated.get(pid, {}), lang)
            columns[pid] = cells
            if any(cells.values()):
                if PAPER_COLUMN_CACHE_ENABLED:
                    try:
                        save_cached_paper_column(pid, user_id, lang, signature, cells)
                    except Exception as exc:
                        logger.warning(f"Paper column cache write skipped (fail-open): {exc}")
                data_flow_monitor.record("paper_column", "miss", user_id=user_id, detail="cached")
            else:
                logger.warning(f"Paper column empty, not cached: {pid}")

    if not any(any(cells.values()) for cells in columns.values()):
        logger.error("All paper columns empty, comparison considered failed")
        return {"paper_columns": columns, "table": ""}

    return {"paper_columns": columns, "table": build_table_markdown(columns, paper_titles, lang)}


def _generate_columns_parallel(
    pending: list, paper_titles: dict, blocks: dict, retrieved: dict,
    profiles: dict, lang: str, user_id: str,
) -> dict:
    """并发生成多篇论文的对比列（每篇一次 LLM 调用，互不依赖）。

    返回 {paper_id: cells}；单篇失败返回空 dict，不影响其它论文（fail-open）。
    """
    if not pending:
        return {}
    workers = min(len(pending), COMPARISON_COLUMN_MAX_WORKERS) if COMPARISON_COLUMN_MAX_WORKERS > 0 else 1
    generated = {}
    if workers <= 1:
        for pid, _ in pending:
            generated[pid] = _build_paper_column(pid, paper_titles, blocks, retrieved, profiles, lang, user_id)
        return generated
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            # 复制上下文，保证并行生成的每一列都能拿到 BYOK 的用户自带配置
            pool.submit(
                contextvars.copy_context().run,
                _build_paper_column, pid, paper_titles, blocks, retrieved,
                profiles, lang, user_id,
            ): pid
            for pid, _ in pending
        }
        for future in as_completed(future_map):
            pid = future_map[future]
            try:
                generated[pid] = future.result()
            except Exception as exc:
                logger.error(f"Paper column generation failed for {pid}: {exc}")
                generated[pid] = {}
    return generated


def generate_analysis(state: ComparisonState) -> dict:
    """基于拼装好的对比表格生成深度分析（集合级一次调用）"""
    lang = state.get("lang", "zh")
    table = state.get("table", "")
    if not (table or "").strip():
        logger.error("Comparison table empty, analysis skipped")
        return {"analysis": ""}

    paper_titles = state.get("paper_titles", {})
    structured = state.get("structured_context") or _build_structured_context(
        state.get("structured_profiles", {}), paper_titles
    )
    system_prompt = _domain.analysis_prompt(lang)
    nl = chr(10)
    user_content = (
        f"请基于以下 {len(paper_titles)} 篇论文的对比表格完成深度分析与 Research Gap 挖掘。"
        + nl * 2
        + "## 对比表格"
        + nl * 2
        + str(table)
        + nl * 2
        + "## 各篇结构化档案（补充参考）"
        + nl * 2
        + str(structured)
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    response = chat_completion(messages, temperature=0.2, provider="comparison", flow="comparison")
    logger.info("Comparison analysis generated from assembled table")
    return {"analysis": (response or "").strip()}


def format_report(state: ComparisonState) -> dict:
    """组装最终报告"""
    table = state.get("table", "")
    analysis = state.get("analysis", "")
    paper_titles = state.get("paper_titles", {})

    title_list = "\n".join(
        f"- {_PAPER_LABELS[i] if i < len(_PAPER_LABELS) else f'P{i+1}'}. {title}"
        for i, title in enumerate(paper_titles.values())
    )

    if state.get("lang") == "en":
        report = (
            f"# Multi-Paper Horizontal Comparison Report\n\n"
            f"**Papers compared:**\n{title_list}\n\n"
            f"---\n\n"
            f"## Comparison Table\n\n"
            f"{table}\n\n"
            f"---\n\n"
            f"## In-Depth Analysis\n\n"
            f"{analysis}\n"
        )
    else:
        report = (
            f"# 多篇文献横向对比报告\n\n"
            f"**参与对比的论文：**\n{title_list}\n\n"
            f"---\n\n"
            f"## 对比表格\n\n"
            f"{table}\n\n"
            f"---\n\n"
            f"## 深度分析报告\n\n"
            f"{analysis}\n"
        )

    return {"final_report": report}


def build_comparison_graph():
    graph = StateGraph(ComparisonState)
    graph.add_node("load_structured", load_structured)
    graph.add_node("retrieve_chunks", retrieve_chunks)
    graph.add_node("generate_paper_columns", generate_paper_columns)
    graph.add_node("generate_analysis", generate_analysis)
    graph.add_node("format_report", format_report)

    graph.add_edge(START, "load_structured")
    graph.add_edge("load_structured", "retrieve_chunks")
    graph.add_edge("retrieve_chunks", "generate_paper_columns")
    graph.add_edge("generate_paper_columns", "generate_analysis")
    graph.add_edge("generate_analysis", "format_report")
    graph.add_edge("format_report", END)

    return graph.compile()


def run_comparison(
    paper_ids: list[str],
    paper_titles: dict[str, str] | None = None,
    lang: str = "zh",
    user_id: str = "",
) -> dict:
    """执行 RAG 驱动的对比工作流

    Args:
        paper_ids: 论文 ID 列表
        paper_titles: {paper_id: display_title}

    Returns:
        {"table": str, "final_report": str, "citations": dict}
    """
    graph = build_comparison_graph()
    result = graph.invoke({
        "paper_ids": paper_ids,
        "paper_titles": paper_titles or {},
        "lang": lang,
        "user_id": user_id,
    })
    citations = dict(result.get("citations", {}))
    citations.update(result.get("structured_citations", {}))
    return {
        "table": result.get("table", ""),
        "final_report": result.get("final_report", ""),
        "citations": citations,
    }
