# -*- coding: utf-8 -*-
"""可溯源校验 —— 不依赖人工标注的抽取准确性验证

核心思想：抽取 prompt 承诺「每个字段的值必须能在论文原文中找到对应文字」。
本模块验证这条契约：对每个已提取字段，检查其值是否在原文中有文本依据。

两级判定：
  1. 确定性判定（零成本）：值以规范化形式在原文中直接出现 → supported
  2. LLM 判定（仅确定性判定未命中时）：值可能是原文的中文翻译/改写，
     由独立 LLM 依据原文判断是否被支持。

注意：本模块校验的是「文本依据」（原文里有没有这句话），不是领域事实真伪，
因此不需要使用者具备论文专业知识。
"""
import json
import logging
import re
from typing import Optional

from src.agents.extraction_agent import ALL_FIELDS, _extract_english_terms, _parse_json_response
from src.services.llm_client import chat_completion

logger = logging.getLogger(__name__)

NOT_MENTIONED = "未提及"

# === 字段 → 期望章节映射（依据抽取 prompt 既有规则 + 论文常规结构）===
FIELD_EXPECTED_SECTIONS = {
    "title": ("header",),
    "authors": ("header",),
    "year": ("header",),
    "task_direction": ("abstract", "introduction"),
    "model_architecture": ("method",),
    "algorithm_idea": ("method",),
    "improvement": ("method",),
    "datasets": ("method", "experiments"),
    "experiment_env": ("experiments",),
    "metrics": ("experiments",),
    "baselines": ("experiments",),
    "comparison_models": ("experiments",),
    "ablation_conclusion": ("experiments", "ablation"),
    "limitations": ("limitations", "discussion", "conclusion"),
    "unsolved_problems": ("limitations", "future work", "conclusion"),
    "optimization_direction": ("future work", "conclusion", "limitations"),
}

_SECTION_HEADING_RE = re.compile(
    r"^[ \t]*(?:\d+(?:\.\d+)*[ \t.\-]*)?("
    r"abstract|related work|future work|introduction|background|methodology|method|approach|"
    r"proposed method|experimental setup|experimental results|experiments?|results?|ablation|"
    r"conclusion|conclusions|discussion|limitations?|references|appendix"
    r")\b",
    re.IGNORECASE | re.MULTILINE,
)

_SECTION_CANON = {
    "abstract": "abstract",
    "introduction": "introduction",
    "related work": "related work",
    "background": "related work",
    "method": "method", "methodology": "method", "approach": "method", "proposed method": "method",
    "experiment": "experiments", "experiments": "experiments", "experimental": "experiments",
    "result": "experiments", "results": "experiments",
    "experimental setup": "experiments", "experimental results": "experiments",
    "ablation": "ablation",
    "conclusion": "conclusion", "conclusions": "conclusion",
    "discussion": "discussion",
    "limitation": "limitations", "limitations": "limitations",
    "future work": "future work",
    "references": "references", "appendix": "appendix",
}


def _canonical_section(name: str) -> str:
    return _SECTION_CANON.get(name.lower().strip(), name.lower().strip())


def _detect_sections(paper_text: str) -> list:
    """检测论文章节边界，返回 [(start_pos, 章节名), ...]，首个边界为 (0, 'header')"""
    boundaries = [(0, "header")]
    for m in _SECTION_HEADING_RE.finditer(paper_text):
        line = paper_text[m.start():].split("\n", 1)[0]
        if len(line.strip()) > 50:
            continue
        boundaries.append((m.start(), _canonical_section(m.group(1))))
    boundaries.sort()
    return boundaries


def _section_at(pos: int, boundaries: list) -> str:
    """返回位置 pos 所在的章节名"""
    name = "header"
    for start, sec in boundaries:
        if pos >= start:
            name = sec
        else:
            break
    return name

VERIFIER_PROMPT = """你是一位严谨的文本依据核查员。给定【字段】、【抽取值】和【论文原文】，请判断：抽取值是否在论文原文中有明确的文本依据。

判定规则：
1. 抽取值必须能在原文中找到对应表述。允许「原文为英文、抽取值为中文翻译」或「原文为中文、抽取值为英文翻译」的情况，只要意思一致即为有依据。
2. 必须基于原文文字判断，禁止仅凭常识或领域知识认定。
3. 如果原文完全没有支持该抽取值的文字，则 supported 为 false。
4. 如果抽取值包含原文没有的内容（部分编造），则 supported 为 false，并在 reason 中说明缺少哪部分。

请只输出一个 json 对象（纯 JSON，不要任何其他文字）：
{
    "supported": true 或 false,
    "span": "原文中最能支持该抽取值的原句（找不到则留空字符串）",
    "reason": "简要说明判定依据"
}"""


def normalize_text(text) -> str:
    """规范化文本：小写、折叠空白、统一引号/破折号，便于匹配"""
    if not text:
        return ""
    text = str(text).lower()
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    return text


def flatten_extraction(extraction: dict) -> list:
    """把嵌套抽取结果展开为有序的 (category, field, value) 列表"""
    rows = []
    if not isinstance(extraction, dict):
        return rows
    for category, keys in ALL_FIELDS.items():
        section = extraction.get(category)
        if not isinstance(section, dict):
            continue
        for key in keys:
            rows.append((category, key, section.get(key, NOT_MENTIONED)))
    return rows


def _find_span(value: str, paper_text: str, window: int = 120):
    """在原文中查找值首次出现的上下文片段。

    返回 (span_text, start_pos)，找不到返回 (None, None)。
    用正则允许词间任意空白但禁止跨行，避免把相邻段落内容误认作同一短语；
    start_pos 为原始文本坐标，可直接用于章节归属判断。
    """
    value_str = str(value).strip()
    if not value_str or len(value_str) < 4:
        return None, None
    pattern = re.sub(r"\\ ", r"\\s+", re.escape(value_str))
    match = re.search("(?i)" + pattern, paper_text)
    if not match:
        return None, None
    if "\n" in match.group(0) or "\r" in match.group(0):
        return None, None
    start = max(0, match.start() - window)
    end = min(len(paper_text), match.end() + window)
    return paper_text[start:end], match.start()


def value_supported_deterministic(value, paper_text: str) -> dict:
    """确定性判定：
      - 精确匹配（保留换行、禁止跨行）→ supported
      - 枚举型字段（含分隔符/列表）英文术语全命中 → supported
      - 值中的英文术语在全文缺失 → 判无依据（missing_terms，可靠幻觉信号）
      - 其余（散文/纯中文）→ 交给 LLM 语义复核
    """
    base = {"span": None, "start": None, "missing_terms": []}
    if isinstance(value, list):
        items = [v for v in value if normalize_text(v) not in ("", NOT_MENTIONED)]
        if not items:
            return {**base, "supported": True, "method": "empty_list"}
        spans = [_find_span(item, paper_text) for item in items]
        if all(s is not None for s, _ in spans):
            first = next(((s, st) for s, st in spans if s is not None), (None, None))
            return {**base, "supported": True, "method": "list", "span": first[0], "start": first[1]}
        missing_items = [item for item, (s, _) in zip(items, spans) if s is None]
        missing_terms = _collect_missing_terms(missing_items, paper_text)
        if missing_terms:
            return {**base, "supported": False, "method": "missing_terms", "missing_terms": missing_terms}
        # 列表项无法精确命中且无缺失术语（多为中文翻译）→ 交 LLM
        return {**base, "supported": False, "method": None}

    nv = normalize_text(value)
    if nv in ("", NOT_MENTIONED):
        return {**base, "supported": True, "method": "placeholder"}

    span, start = _find_span(value, paper_text)
    if span:
        return {**base, "supported": True, "method": "exact", "span": span, "start": start}

    missing_terms = _collect_missing_terms([str(value)], paper_text)
    if missing_terms:
        return {**base, "supported": False, "method": "missing_terms", "missing_terms": missing_terms}

    terms = _extract_english_terms(str(value))
    if terms and _is_enumeration(str(value)):
        return {**base, "supported": True, "method": "terms"}

    # 散文/纯中文等需要语义判断 → 交 LLM
    return {**base, "supported": False, "method": None}


_ENUM_SEPARATORS = ("、", "；", "，", ",", ";")


def _is_enumeration(value: str) -> bool:
    """判断是否为枚举型内容（数据集/指标/基线列表）：
    必须被分隔符切分成多个分块，且每个分块都含英文术语、长度适中（非长散文）。"""
    if not isinstance(value, str):
        return False
    chunks = [c for c in re.split(r"[、；，,;]+", value) if c.strip()]
    if len(chunks) < 2:
        return False
    for chunk in chunks:
        if not _extract_english_terms(chunk):
            return False
        if len(chunk.strip()) > 60:
            return False
    return True


def _extract_english_tokens(text) -> list:
    """提取单词级英文 token（用于缺失术语检测，避免整句分组误判）"""
    return [t for t in re.findall(r"[A-Za-z][A-Za-z0-9_.\-]*", str(text)) if len(t) >= 2]


def _collect_missing_terms(value, paper_text: str, max_terms: int = 12) -> list:
    """提取值中的英文术语，返回在全文（大小写不敏感）中找不到的术语列表"""
    if isinstance(value, list):
        search_text = " ".join(str(v) for v in value)
    else:
        search_text = str(value)
    np_lower = paper_text.lower()
    missing = []
    seen = set()
    for token in _extract_english_tokens(search_text):
        key = token.lower()
        if key in seen:
            continue
        seen.add(key)
        if key not in np_lower:
            missing.append(token)
        if len(missing) >= max_terms:
            break
    return missing


def _call_verifier_llm(field: str, value, paper_text: str, provider: str, max_chars: int) -> dict:
    """调用独立 LLM 复核字段是否有原文依据，优先 JSON mode，失败回退普通解析。

    上下文优先取该字段期望章节的原文（如 optimization_direction → Future Work/Conclusion），
    避免抽样窗口漏掉论文中后部的章节；期望章节不存在时回退术语定位/均匀抽样。
    """
    boundaries = _detect_sections(paper_text)
    expected = FIELD_EXPECTED_SECTIONS.get(field, ())
    source = _section_text(paper_text, boundaries, expected, max_chars) or _build_source_context(value, paper_text, max_chars)
    messages = [
        {"role": "system", "content": "你是一位严谨的文本依据核查员。请以 json 格式输出判定结果。"},
        {"role": "user", "content": f"{VERIFIER_PROMPT}\n\n【字段】\n{field}\n\n【抽取值】\n{value}\n\n【论文原文】\n{source}\n\n请以 json 格式输出。\n"},
    ]
    try:
        response = chat_completion(
            messages, temperature=0.0, provider=provider, flow="eval",
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        logger.warning("Verifier JSON mode failed (%s), retrying plain", exc)
        try:
            response = chat_completion(
                messages, temperature=0.0, provider=provider, flow="eval",
            )
        except Exception as exc2:
            logger.error("Verifier LLM 调用失败: %s", exc2)
            return {
                "supported": False, "method": "llm_failed", "span": "",
                "reason": f"复核模型调用失败: {exc2}",
            }
    try:
        data = _parse_json_response(response)
    except ValueError:
        verdict = _heuristic_verdict(response)
        if verdict is None:
            logger.warning("Verifier returned non-JSON response: %s", str(response)[:200])
            return {"supported": False, "method": "llm_parse_failed", "span": "", "reason": "复核模型未返回有效 JSON"}
        return {
            "supported": verdict,
            "method": "llm_heuristic",
            "span": "",
            "reason": "依据复核模型非 JSON 回复解析: " + str(response)[:240],
        }

    supported = bool(data.get("supported", data.get("result")))
    return {
        "supported": supported,
        "method": "llm",
        "span": str(data.get("span", "") or ""),
        "reason": str(data.get("reason", "") or ""),
    }


def _section_text(paper_text: str, boundaries: list, section_names, max_chars: int) -> str:
    """提取指定章节的原文片段（按章节边界切分后拼接，截断到 max_chars），
    指定章节不存在时返回空字符串。"""
    if not section_names:
        return ""
    names = set(section_names)
    ranges = []
    for i, (start, sec) in enumerate(boundaries):
        if sec in names:
            end = boundaries[i + 1][0] if i + 1 < len(boundaries) else len(paper_text)
            ranges.append((start, end))
    if not ranges:
        return ""
    parts = []
    used = 0
    for start, end in ranges:
        if used >= max_chars:
            break
        chunk = paper_text[start:end]
        if used + len(chunk) > max_chars:
            chunk = chunk[: max_chars - used]
        parts.append(chunk)
        used += len(chunk)
    return "\n\n...[章节内省略]...\n\n".join(parts)


def _build_source_context(value, paper_text: str, max_chars: int) -> str:
    """为复核构建聚焦的原文上下文：按值中的英文术语首次命中位置聚簇成若干窗口，
    无英文术语（纯中文翻译值）则全文均匀抽样，避免漏掉后文（指标/局限性）。"""
    if isinstance(value, list):
        search_text = " ".join(str(v) for v in value)
    else:
        search_text = str(value)
    terms = _extract_english_terms(search_text)
    if terms:
        np_lower = paper_text.lower()
        positions = []
        seen = set()
        for term in terms:
            term_lower = term.lower()
            if term_lower in seen:
                continue
            seen.add(term_lower)
            idx = np_lower.find(term_lower)
            if idx >= 0:
                positions.append(idx)
        if positions:
            return _windows_from_positions(positions, paper_text, max_chars)

    return _sample_evenly(paper_text, max_chars)


def _windows_from_positions(positions, paper_text: str, max_chars: int, cluster_gap: int = 2000) -> str:
    """把术语命中位置按间距聚簇，每簇取一个上下文窗口后拼接"""
    positions = sorted(set(positions))
    if not positions:
        return _sample_evenly(paper_text, max_chars)
    clusters = []
    current = [positions[0]]
    for pos in positions[1:]:
        if pos - current[-1] <= cluster_gap:
            current.append(pos)
        else:
            clusters.append(current)
            current = [pos]
    clusters.append(current)

    per_cluster = max_chars // len(clusters)
    parts = []
    for cluster in clusters:
        center = cluster[len(cluster) // 2]
        half = per_cluster // 2
        start = max(0, center - half)
        end = min(len(paper_text), start + per_cluster)
        if end <= start:
            continue
        parts.append(paper_text[start:end])
    return "\n\n...[中间省略]...\n\n".join(parts)


def _sample_evenly(paper_text: str, max_chars: int, n_windows: int = 5) -> str:
    """在全文均匀抽样若干窗口拼接，覆盖论文各章节（避免漏掉中后部的指标/局限性）"""
    if len(paper_text) <= max_chars:
        return paper_text
    window = max_chars // n_windows
    total = len(paper_text)
    centers = sorted({0, total - 1} | {
        int(total * i / (n_windows - 1)) for i in range(1, n_windows - 1)
    })
    parts = []
    for center in centers:
        start = max(0, center - window // 2)
        end = min(len(paper_text), start + window)
        if end <= start:
            continue
        parts.append(paper_text[start:end])
    return "\n\n...[中间省略]...\n\n".join(parts)


def _heuristic_verdict(text: str):
    """从复核模型的非 JSON（markdown 等）回复中启发式提取判定结论"""
    t = text or ""
    if any(m in t for m in ("❌", "无依据", "未找到", "未通过", "不支持", "不存在", "未发现")):
        return False
    if any(m in t for m in ("✅", "有依据", "已找到", "已通过", "支持", "存在")):
        return True
    return None


def verify_extraction_grounding(
    extraction: dict,
    paper_text: str,
    use_llm: bool = True,
    llm_provider: str = "default",
    max_llm_chars: int = 15000,
) -> dict:
    """验证一篇抽取结果每个字段的原文可溯源性，返回统计与逐字段明细"""
    rows = flatten_extraction(extraction)
    boundaries = _detect_sections(paper_text)
    total = 0
    supported = 0
    not_mentioned = 0
    fields = []
    unsupported_fields = []
    off_section_fields = []

    for category, key, value in rows:
        if isinstance(value, list):
            is_placeholder = all(normalize_text(v) in ("", NOT_MENTIONED) for v in value)
        else:
            is_placeholder = normalize_text(value) in ("", NOT_MENTIONED)

        if is_placeholder:
            fields.append({
                "category": category, "field": key, "value": value,
                "supported": True, "method": "placeholder", "span": None, "reason": "未提及",
                "source_section": None, "expected_section": None, "section_match": None,
            })
            not_mentioned += 1
            continue

        total += 1
        det = value_supported_deterministic(value, paper_text)
        record = {"category": category, "field": key, "value": value}
        expected = FIELD_EXPECTED_SECTIONS.get(key)
        start = det.get("start")
        source_section = _section_at(start, boundaries) if start is not None else None
        section_match = source_section in expected if (expected and source_section) else None
        record["expected_section"] = expected
        record["source_section"] = source_section
        record["section_match"] = section_match

        if det["supported"]:
            record.update({
                "supported": True, "method": det["method"],
                "span": det.get("span"), "reason": "",
            })
            if section_match is False:
                off_section_fields.append(record)
            supported += 1
        elif det.get("method") == "missing_terms":
            record.update({
                "supported": False, "method": "missing_terms", "span": None,
                "reason": "以下英文术语在论文原文中未找到: " + ", ".join(det.get("missing_terms", [])),
            })
            unsupported_fields.append(record)
        elif use_llm:
            llm = _call_verifier_llm(key, value, paper_text, llm_provider, max_llm_chars)
            record.update(llm)
            if llm.get("supported"):
                supported += 1
            else:
                unsupported_fields.append(record)
        else:
            record.update({
                "supported": False, "method": None, "span": None,
                "reason": "确定性判定未命中，且未启用 LLM 复核",
            })
            unsupported_fields.append(record)

        fields.append(record)

    support_rate = round(supported / total, 4) if total else 1.0
    return {
        "total_fields": total,
        "not_mentioned": not_mentioned,
        "supported": supported,
        "unsupported": len(unsupported_fields),
        "support_rate": support_rate,
        "fields": fields,
        "unsupported_fields": unsupported_fields,
        "off_section_fields": off_section_fields,
    }
