# -*- coding: utf-8 -*-
"""AI论文结构化抽取 Agent - LangGraph 多阶段工作流

流程: parse_chunks -> extract_each (并行) -> merge_results -> validate
策略: 全字段抽取 + 反幻觉 Prompt + 首 chunk 强制保留 + 并行 + 保守幻觉过滤
"""
import json
import logging
import time
import re
import contextvars
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from src.domains import get_domain, load_domain
from src.services.llm_client import chat_completion

logger = logging.getLogger(__name__)


class ExtractionState(TypedDict, total=False):
    paper_text: str
    chunks: list
    extractions: list
    merged_result: dict
    extraction_result: dict
    extraction_error: bool
    known_fields: dict
    custom_prompt: str
    field_structure: dict
    provider: str


# === 领域包（Domain Pack）===
# 抽取 schema、反幻觉规则、分块参数全部来自 domains/<name>/。
# 切换领域：新增 domains/<name>/ 目录 + 设置环境变量 DOMAIN_PACK，本文件无需改动。
_domain = get_domain()

EXTRACTION_SYSTEM_PROMPT = _domain.extraction_prompt(_domain.default_lang)
FULL_EXTRACTION_PROMPT = EXTRACTION_SYSTEM_PROMPT


# 「原文未提及」的兜底文案，由领域包定义
NOT_MENTIONED = _domain.not_mentioned(_domain.default_lang)


_METADATA_FIELDS = ("title", "authors", "year")


def _metadata_exclusion_note(known_fields):
    """构建【请勿提取】指令：仅当字段确实由系统通过 PDF 元数据提供时才禁止 LLM 提取"""
    provided = [k for k in _METADATA_FIELDS if known_fields and known_fields.get(k)]
    if not provided:
        return ""
    labels = "、".join(f'"{k}"' for k in provided)
    return (
        '【重要】' + labels
        + ' 字段已由系统通过 PDF 元数据提供，请勿提取，在输出中直接填"'
        + NOT_MENTIONED + '"即可。'
    )


def _known_fields_note(known_fields):
    if not known_fields:
        return ""
    items = [f"{k}: {v}" for k, v in known_fields.items() if v]
    if not items:
        return ""
    return "【系统已提供】\n" + "\n".join(items)


def _apply_known_fields(data, known_fields, field_structure=None):
    if not known_fields or not isinstance(data, dict):
        return data
    # 仅当结果结构中包含"基础信息"分类时才注入已知字段（title/authors/year），
    # 避免在自定义模板结果中凭空添加系统模板的分类。
    if field_structure and "基础信息" not in field_structure:
        return data
    base = data.setdefault("基础信息", {})
    for key, value in known_fields.items():
        if value:
            base[key] = value
    return data

# === 配置（来自领域包 chunking 段，缺省时回退到原有默认值）===
MAX_WORKERS = int(_domain.chunk_param("max_workers", 4))
MAX_CHUNKS = int(_domain.chunk_param("max_chunks", 8))
CHUNK_SIZE = int(_domain.chunk_param("chunk_size", 12000))
OVERLAP = int(_domain.chunk_param("overlap", 500))
SHORT_PAPER_THRESHOLD = int(_domain.chunk_param("short_paper_threshold", 15000))

# 分块锚点与高价值关键词（决定长文的切分与选段策略）
_CHUNK_MARKERS = tuple(_domain.chunk_param("markers") or ())
_HIGH_VALUE_KEYWORDS = tuple(_domain.chunk_param("high_value_keywords") or ())
_MIN_ENGLISH_TERMS = int(_domain.min_english_terms)

# === JSON 输出约束 ===
# 强制模型输出合法 JSON 对象（百炼/DashScope compatible-mode 支持 response_format）
EXTRACTION_RESPONSE_FORMAT = {"type": "json_object"}
REPAIR_PROMPT = (
    "你上一条输出不是合法的 JSON 对象。请重新输出，且只输出一个符合要求结构的 JSON 对象，"
    "不要包含任何解释、markdown 代码围栏或多余文字。"
)


# === 所有字段定义（来自 domains/<name>/schema.json）===

ALL_FIELDS = _domain.field_structure

def _build_prompt_from_schema(schema: dict) -> str:
    """根据自定义 schema 构建专属抽取 prompt（复用领域包的 anti-hallucination 规则）"""
    return _domain.extraction_prompt(_domain.default_lang, schema=schema)

# 通用套话模式（LLM 经常编造的内容），来自 domains/<name>/domain.json
_HALLUCINATION_PATTERNS = _domain.hallucination_patterns


# === 节点函数 ===

def _chunk_text(text, chunk_size=CHUNK_SIZE, overlap=OVERLAP):
    markers = _CHUNK_MARKERS

    sections = []
    lines = text.split("\n")
    current_section = []

    for line in lines:
        stripped = line.strip().lower()
        if any(stripped.startswith(m) for m in markers) and current_section:
            sections.append("\n".join(current_section))
            current_section = [line]
        else:
            current_section.append(line)

    if current_section:
        sections.append("\n".join(current_section))

    chunks = []
    for section in sections:
        if len(section) > chunk_size:
            start = 0
            while start < len(section):
                end = start + chunk_size
                chunks.append(section[start:end])
                start = end - overlap
        else:
            chunks.append(section)

    return chunks


def _score_chunk(chunk, idx, total_chunks):
    score = 0.0
    text_lower = chunk.lower()

    high_value_keywords = _HIGH_VALUE_KEYWORDS
    for kw in high_value_keywords:
        if kw in text_lower:
            score += 2.0

    if idx == 0:
        score += 5.0
    elif idx <= 2:
        score += 2.0
    if idx >= total_chunks - 2:
        score += 3.0

    numbers = len(re.findall(r'\d+\.?\d*%?', chunk))
    score += min(numbers * 0.1, 3.0)

    if len(chunk.strip()) < 500:
        score -= 5.0

    return score


def _select_key_chunks(chunks, max_chunks=MAX_CHUNKS):
    valid = [(i, c) for i, c in enumerate(chunks) if len(c.strip()) >= 100]

    if len(valid) <= max_chunks:
        return [c for _, c in valid]

    scored = [(i, _score_chunk(c, i, len(valid)), c) for i, c in valid]
    scored.sort(key=lambda x: x[1], reverse=True)

    selected = []
    selected_indices = set()

    for orig_idx, _, c in scored:
        if len(selected) >= max_chunks:
            break
        selected.append((orig_idx, c))
        selected_indices.add(orig_idx)

    # 强制保留首尾
    first_idx = valid[0][0]
    last_idx = valid[-1][0]
    for force_idx in [first_idx, last_idx]:
        if force_idx not in selected_indices:
            if len(selected) >= max_chunks:
                selected.pop()
            selected.append((force_idx, chunks[force_idx]))
            selected_indices.add(force_idx)

    selected.sort(key=lambda x: x[0])
    result = [c for _, c in selected]
    logger.info(f"Selected {len(result)} chunks from {len(valid)} valid chunks")
    return result


def _extract_single_chunk(idx, total, chunk, known_fields=None, custom_prompt=None, provider="extraction"):
    start_time = time.time()
    system_prompt = custom_prompt or EXTRACTION_SYSTEM_PROMPT
    note = _known_fields_note(known_fields)
    if note:
        system_prompt = system_prompt + "\n\n" + note
    exclusion = _metadata_exclusion_note(known_fields)
    if exclusion:
        system_prompt = system_prompt + "\n\n" + exclusion
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"以下是论文的第 {idx+1}/{total} 部分，请严格从这段原文中提取信息：\n\n{chunk}"},
    ]
    try:
        response = chat_completion(
            messages, temperature=0.05, provider=provider, flow="extraction",
            response_format=EXTRACTION_RESPONSE_FORMAT,
        )
        logger.info(f"Extracted chunk {idx+1}/{total} in {time.time()-start_time:.1f}s")
        return (idx, response)
    except Exception as exc:
        logger.error(f"Failed to extract chunk {idx+1}: {exc}")
        return (idx, "")


def parse_chunks(state):
    text = state["paper_text"]
    all_chunks = _chunk_text(text)
    selected = _select_key_chunks(all_chunks)
    logger.info(f"Parsed {len(all_chunks)} chunks, selected {len(selected)} from {len(text)} chars")
    return {"chunks": selected}


def extract_each(state):
    chunks = state.get("chunks", [])
    if not chunks:
        return {"extractions": []}

    total = len(chunks)
    start_time = time.time()

    results = [None] * total
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, total)) as executor:
        futures = {}
        for idx, chunk in enumerate(chunks):
            future = executor.submit(
                # contextvars 不会自动传递到线程池；显式复制当前上下文，
                # 否则并行的各个 chunk 会丢失 BYOK 的用户自带配置。
                contextvars.copy_context().run,
                _extract_single_chunk, idx, total, chunk,
                state.get("known_fields", {}), state.get("custom_prompt"),
                state.get("provider", "extraction"),
            )
            futures[future] = idx
        for future in as_completed(futures):
            chunk_idx, response = future.result()
            results[chunk_idx] = response

    extractions = [r for r in results if r is not None]
    logger.info(f"Parallel extraction: {len(extractions)} chunks in {time.time()-start_time:.1f}s")
    return {"extractions": extractions}


# === 反幻觉过滤 ===

def _extract_english_terms(text):
    """从文本中提取英文术语（模型名、数据集名、技术词汇等）"""
    # 匹配连续的英文单词/短语（至少2个字符）
    terms = re.findall(r'[A-Za-z][A-Za-z0-9_\-.]+(?:\s+[A-Za-z0-9_\-.]+)*', text)
    return [t.strip() for t in terms if len(t.strip()) >= 2]


def _normalize_match(text):
    """归一化匹配文本：去下划线/连字符/空白并小写，兼容被拍平的下标与变量写法"""
    return re.sub(r"[\s_\-]", "", (text or "").lower())


def _is_likely_hallucination(value, paper_text):
    """
    非常保守的幻觉检测：
    - 匹配通用 AI 安全套话模式 → 幻觉
    - 值中有英文术语但全部都不在原文中 → 可能是编造的英文内容
    - 纯中文值 → 不轻易过滤（可能是合法翻译）
    """
    if not value or str(value).strip() in (NOT_MENTIONED, ""):
        return False

    value_str = str(value)
    text_norm = _normalize_match(paper_text)

    # 1. 检查通用套话模式（最可靠的幻觉指标）
    for pattern in _HALLUCINATION_PATTERNS:
        if pattern in value_str:
            return True

    # 2. 提取值中的英文术语
    english_terms = _extract_english_terms(value_str)

    if not english_terms:
        # 纯中文值：不过滤（可能是合法的理论翻译）
        return False

    # 3. 有英文术语：归一化后检查匹配情况
    found = 0
    for term in english_terms:
        if _normalize_match(term) in text_norm:
            found += 1

    # 只有当有 3+ 个英文术语且全部都不匹配时才怀疑
    # （说明 LLM 编造了论文中不存在的英文术语/模型名）
    return found == 0 and len(english_terms) >= _MIN_ENGLISH_TERMS


def _is_paper_english(text):
    """判断论文是否主要为英文"""
    sample = text[:2000]
    latin_chars = sum(1 for c in sample if c.isascii() and c.isalpha())
    total_chars = sum(1 for c in sample if not c.isspace())
    return total_chars > 0 and latin_chars / total_chars > 0.7


def _filter_list_value(items, paper_text):
    """过滤列表中的幻觉条目"""
    if not isinstance(items, list):
        return items

    filtered = []
    removed = 0
    for item in items:
        if _is_likely_hallucination(item, paper_text):
            removed += 1
            logger.warning(f"  Filtered hallucinated list item: {str(item)[:60]}...")
        else:
            filtered.append(item)

    if removed > 0:
        logger.info(f"  Removed {removed}/{len(items)} hallucinated items from list")

    return filtered if filtered else NOT_MENTIONED


def _filter_hallucinations(data, paper_text, field_structure=None):
    """保守的反幻觉过滤"""
    filtered_count = 0
    for section_name, field_keys in (field_structure or ALL_FIELDS).items():
        section_data = data.get(section_name, {})
        for key in field_keys:
            value = section_data.get(key, NOT_MENTIONED)
            if not value or str(value) == NOT_MENTIONED:
                continue

            # 列表类型：逐条过滤
            if isinstance(value, list):
                original_len = len(value)
                filtered_list = _filter_list_value(value, paper_text)
                if isinstance(filtered_list, list) and len(filtered_list) < original_len:
                    section_data[key] = filtered_list
                    filtered_count += (original_len - len(filtered_list))
                elif filtered_list == NOT_MENTIONED:
                    section_data[key] = NOT_MENTIONED
                    filtered_count += original_len
            else:
                # 单值：检查是否幻觉
                if _is_likely_hallucination(value, paper_text):
                    logger.warning(f"Hallucination filtered: {section_name}.{key} = {str(value)[:80]}...")
                    section_data[key] = NOT_MENTIONED
                    filtered_count += 1

    if filtered_count > 0:
        logger.info(f"Total filtered: {filtered_count} hallucinated values")
    return data


# === JSON 解析与结构收敛 ===

def _parse_json_response(raw) -> dict:
    """从 LLM 回复中稳健解析 JSON 对象（兼容纯对象、fenced code block、前后解释文字）

    失败时抛 ValueError，由调用方决定修复重试或标记 parse_error。
    """
    if not raw or not isinstance(raw, str) or not raw.strip():
        raise ValueError("empty LLM response")
    text = raw.strip()

    # 1. 直接解析（JSON mode 下最常命中）
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, TypeError):
        pass

    # 2. fenced code block：```json ... ``` 或 ``` ... ```
    for fence in re.findall(r"```(?:json)?\s*(.*?)```", text, re.DOTALL):
        try:
            data = json.loads(fence.strip())
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            continue

    # 3. 提取首个 {...} 块（覆盖多余前缀/后缀解释文字）
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass

    raise ValueError("no valid JSON object found in LLM response")


def _coerce_schema(data, field_structure=None):
    """把抽取结果收敛到 schema：补齐缺失分类/字段为「未提及」，并规范化值为字符串或字符串列表"""
    structure = field_structure or ALL_FIELDS
    if not isinstance(data, dict):
        data = {}
    for section, keys in structure.items():
        section_data = data.get(section)
        if not isinstance(section_data, dict):
            section_data = {}
            data[section] = section_data
        for key in keys:
            value = section_data.get(key, NOT_MENTIONED)
            if isinstance(value, list):
                cleaned = [str(item).strip() for item in value if item is not None and str(item).strip()]
                section_data[key] = cleaned if cleaned else NOT_MENTIONED
            elif value is None or not str(value).strip():
                section_data[key] = NOT_MENTIONED
            elif not isinstance(value, str):
                section_data[key] = str(value)
            else:
                section_data[key] = value
    return data


# === 合并 ===

def merge_results(state):
    extractions = state.get("extractions", [])
    paper_text = state.get("paper_text", "")
    field_structure = state.get("field_structure") or ALL_FIELDS

    if not extractions:
        return {"merged_result": {}}

    parsed_results = []
    for raw in extractions:
        if not raw:
            continue
        try:
            parsed = _parse_json_response(raw)
            parsed_results.append(_coerce_schema(parsed, field_structure))
        except ValueError:
            continue

    if not parsed_results:
        return {"merged_result": {"raw": "\n".join(extractions), "parse_error": True}}

    if len(parsed_results) == 1:
        data = parsed_results[0]
        data = _filter_hallucinations(data, paper_text, field_structure)
        return {"merged_result": data}

    # 多份结果：逐字段合并
    merged = {}
    for section_name, field_keys in field_structure.items():
        merged[section_name] = {}
        for key in field_keys:
            candidates = []
            for result in parsed_results:
                value = result.get(section_name, {}).get(key, NOT_MENTIONED)
                if value and str(value) != NOT_MENTIONED:
                    candidates.append(value)

            if not candidates:
                merged[section_name][key] = NOT_MENTIONED
            elif len(candidates) >= 2:
                # 多个 chunk 都提到 → 可信，取最详细的
                merged[section_name][key] = max(candidates, key=lambda v: len(str(v)))
            else:
                # 仅 1 个 chunk 提到 → 保守保留（merge 后统一做幻觉过滤）
                merged[section_name][key] = candidates[0]

    # 全局幻觉过滤
    merged = _filter_hallucinations(merged, paper_text, field_structure)

    total_fields = sum(len(f) for f in field_structure.values())
    filled = sum(
        1 for s in field_structure for k in field_structure[s]
        if merged.get(s, {}).get(k, NOT_MENTIONED) != NOT_MENTIONED
    )
    logger.info(f"Merged {len(parsed_results)} results, coverage: {filled}/{total_fields}")
    return {"merged_result": merged}


def validate(state):
    merged = state.get("merged_result", {})
    field_structure = state.get("field_structure") or ALL_FIELDS
    _coerce_schema(merged, field_structure)

    if merged.get("parse_error"):
        return {"extraction_result": merged, "extraction_error": True}
    return {"extraction_result": merged, "extraction_error": False}


# === Graph ===

def build_extraction_graph():
    graph = StateGraph(ExtractionState)
    graph.add_node("parse_chunks", parse_chunks)
    graph.add_node("extract_each", extract_each)
    graph.add_node("merge_results", merge_results)
    graph.add_node("validate", validate)
    graph.add_edge(START, "parse_chunks")
    graph.add_edge("parse_chunks", "extract_each")
    graph.add_edge("extract_each", "merge_results")
    graph.add_edge("merge_results", "validate")
    graph.add_edge("validate", END)
    return graph.compile()


# === 入口 ===

def _effective_field_structure(schema):
    """自定义 schema 存在时使用其字段结构，否则使用默认 ALL_FIELDS"""
    if not schema:
        return ALL_FIELDS
    return {cat: list(fields.keys()) for cat, fields in schema.items()}


def run_extraction(paper_text, known_fields=None, schema=None, provider="extraction", domain_name=None):
    # 领域包模板 → 使用该领域自己的 prompt 与字段结构；
    # 自定义 schema → 在默认领域模板上派生 prompt；
    # 都没有 → 使用默认领域包（DOMAIN_PACK）。
    # 长短文两条路径均按该结构抽取/合并/校验
    if domain_name:
        pack = load_domain(domain_name)
        custom_prompt = pack.extraction_prompt(pack.default_lang)
        field_structure = pack.field_structure
    else:
        custom_prompt = _build_prompt_from_schema(schema) if schema is not None else None
        field_structure = _effective_field_structure(schema)
    total_start = time.time()
    if len(paper_text) < SHORT_PAPER_THRESHOLD:
        logger.info(f"Short paper ({len(paper_text)} chars), using fast path")
        result = _fast_extraction(paper_text, known_fields, custom_prompt, field_structure, provider)
        logger.info(f"Fast extraction done in {time.time()-total_start:.1f}s")
    else:
        logger.info(f"Long paper ({len(paper_text)} chars), using parallel pipeline")
        graph = build_extraction_graph()
        result = graph.invoke({
            "paper_text": paper_text,
            "known_fields": known_fields or {},
            "custom_prompt": custom_prompt,
            "field_structure": field_structure,
            "provider": provider,
        })
        result = {
            "extraction_result": result.get("extraction_result", {}),
            "extraction_error": result.get("extraction_error", True),
        }
        logger.info(f"Extraction done in {time.time()-total_start:.1f}s")

    result["extraction_result"] = _apply_known_fields(
        result.get("extraction_result", {}), known_fields or {}, field_structure
    )
    return result


def _fast_extraction(paper_text, known_fields=None, custom_prompt=None, field_structure=None, provider="extraction"):
    truncated = paper_text[:SHORT_PAPER_THRESHOLD]
    system_prompt = custom_prompt or FULL_EXTRACTION_PROMPT
    note = _known_fields_note(known_fields)
    if note:
        system_prompt = system_prompt + "\n\n" + note
    exclusion = _metadata_exclusion_note(known_fields)
    if exclusion:
        system_prompt = system_prompt + "\n\n" + exclusion
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"请严格从以下论文原文中提取结构化信息：\n\n{truncated}"},
    ]
    try:
        response = chat_completion(
            messages, temperature=0.05, provider=provider, flow="extraction",
            response_format=EXTRACTION_RESPONSE_FORMAT,
        )
        try:
            data = _parse_json_response(response)
        except ValueError:
            # JSON mode 失败率极低，但 fast 路径一次失败即整篇失败，值得一次修复重试
            logger.warning("Fast extraction returned invalid JSON, retrying once with repair prompt")
            repair_messages = messages + [{"role": "user", "content": REPAIR_PROMPT}]
            response = chat_completion(
                repair_messages, temperature=0.05, provider=provider, flow="extraction",
                response_format=EXTRACTION_RESPONSE_FORMAT,
            )
            data = _parse_json_response(response)

        data = _coerce_schema(data, field_structure)
        data = _filter_hallucinations(data, paper_text, field_structure)
        return {"extraction_result": data, "extraction_error": False}
    except Exception as exc:
        logger.error(f"Fast extraction failed: {exc}")
        return {"extraction_result": {"raw_response": "", "parse_error": True}, "extraction_error": True}
