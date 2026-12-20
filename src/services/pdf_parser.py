"""PDF 解析模块 - 基于 PyMuPDF"""
import re
import fitz  # PyMuPDF
from pathlib import Path
from typing import Optional


def _extract_year_from_date(date_str: str) -> str:
    if not date_str:
        return ""
    m = re.search(r"(19|20)\d{2}", date_str)
    return m.group(0) if m else ""


def _extract_year_from_text(text: str) -> str:
    m = re.search(r"(19|20)\d{2}", text or "")
    return m.group(0) if m else ""


# arXiv 首页页眉：arXiv:2402.04927v3 [math.PR] 29 Jan 2025（竖排 90° 文本，逻辑顺序不变）
_ARXIV_HEADER_YEAR_RE = re.compile(
    r"arXiv[:.]?\s*\d{4}\.\d{4,5}v?\d*\s*(?:\[[^\]]*\]\s*)?\d{1,2}\s+[A-Za-z]{3}\s+(20\d{2})",
    re.IGNORECASE,
)


def _extract_year_from_arxiv_header(text: str) -> str:
    """从 arXiv 首页页眉日期提取年份（如 'arXiv:2402.04927v3 [math.PR] 29 Jan 2025' → 2025）

    优先于首页第一个 4 位数（后者可能抓到 arXiv 编号里的投稿年 2402→2024）。
    """
    m = _ARXIV_HEADER_YEAR_RE.search(text or "")
    return m.group(1) if m else ""

# arXiv 首页页眉水印行（用于从标题候选中排除，如 arXiv:2402.04927v3  [math.PR]  29 Jan 2025）
_ARXIV_WATERMARK_RE = re.compile(
    r"arXiv[:.]?\s*\d{4}\.\d{4,5}v?\d*",
    re.IGNORECASE,
)


def _is_arxiv_watermark(text: str) -> bool:
    """判断一行文本是否为 arXiv 页眉水印（不应作为标题或年份来源）"""
    return bool(_ARXIV_WATERMARK_RE.match(text or ""))


# 机构/单位关键词，用于从首页文本识别作者行时排除单位行
_AFFILIATION_KEYWORDS = (
    "university", "department", "institute", "laboratory", "laboratories",
    "school", "college", "faculty", "academy", "research", "centre",
    "center", "corp", "inc", "ltd", "google", "microsoft", "amazon",
    "facebook", "meta", "alibaba", "tencent", "baidu", "huawei", "lab",
)

# 标题常见小写停用词（作者行几乎不会出现）
_TITLE_STOPWORDS = {
    "a", "an", "the", "of", "for", "with", "in", "on", "to", "from",
    "by", "at", "via", "using", "toward", "towards",
}


def _extract_authors_from_first_page(first_text: str) -> str:
    """从首页文本启发式提取作者列表（PDF Info 元数据缺失时的兜底）

    保守策略：作者行需以逗号或 "and" 分隔 2 个以上作者片段、每片段 1~4 个词且首字母大写，
    且作者片段数较多或后文紧跟机构行才判定为作者行，避免把带逗号的标题误判为作者。
    未识别到时返回空串，交由 LLM 兜底提取。
    """
    lines = [ln.strip() for ln in (first_text or "").split("\n") if ln.strip()]

    def _has_affiliation_ahead(idx):
        for j in range(idx + 1, min(idx + 4, len(lines))):
            if any(k in lines[j].lower() for k in _AFFILIATION_KEYWORDS):
                return True
        return False

    def _author_segments(line):
        low = line.lower()
        if any(k in low for k in _AFFILIATION_KEYWORDS):
            return []
        if line.endswith((".", ":", "。", "：")):
            return []
        words_lower = [w.strip(".,;:") for w in line.split()]
        if any(w in _TITLE_STOPWORDS for w in words_lower):
            return []
        segments = [s.strip() for s in re.split(r"[,;，；]|\band\b", line) if s.strip()]
        if len(segments) < 2:
            return []
        for seg in segments:
            words = [w.strip().rstrip("*†‡0123456789") for w in seg.split() if w.strip()]
            if not (1 <= len(words) <= 4):
                return []
            alpha = [w for w in words if w[:1].isalpha()]
            if not alpha or not all(w[0].isupper() for w in alpha):
                return []
        return segments

    found = []
    for i, line in enumerate(lines[1:35], start=1):
        segments = _author_segments(line)
        if not segments:
            if found:
                break
            continue
        if len(segments) >= 3 or _has_affiliation_ahead(i):
            found.append(", ".join(segments))
        elif found:
            break
    return ", ".join(found)


def _extract_title_from_first_page(page) -> str:
    """从第一页按字号提取标题（支持跨行标题）

    标题通常是首页字号最大的文本；按最大字号阈值收集页面顶部区域的文本行并合并。
    任何异常或取不到 dict 数据时返回空串，交由上层兜底（lines[0] / 文件名）。
    """
    try:
        data = page.get_text("dict")
        page_height = float(data.get("height") or 0)
        lines = []
        for block in data.get("blocks", []):
            if block.get("type") != 0:  # 只处理文本块
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                text = "".join(s.get("text", "") for s in spans).strip()
                if not text:
                    continue
                size = max((s.get("size", 0) for s in spans), default=0)
                bbox = line.get("bbox", (0, 0, 0, 0))
                lines.append({"text": text, "size": size, "y0": bbox[1], "x0": bbox[0]})
        if not lines:
            return ""
        # 排除 arXiv 页眉水印行（字号常与标题相同，不应混入标题）
        lines = [l for l in lines if not _is_arxiv_watermark(l["text"])]
        if not lines:
            return ""
        max_size = max(l["size"] for l in lines)
        if max_size <= 0:
            return ""
        # 只取顶部区域 + 接近最大字号的文本行（排除作者/正文等小字）
        top_limit = page_height * 0.5 if page_height else float("inf")
        threshold = max_size * 0.8
        title_lines = [l for l in lines if l["size"] >= threshold and l["y0"] <= top_limit]
        if not title_lines:
            return ""
        title_lines.sort(key=lambda l: (round(l["y0"], 1), l["x0"]))
        return " ".join(l["text"] for l in title_lines).strip()
    except Exception:
        return ""


def extract_text_from_pdf(filepath: str, max_pages: Optional[int] = None) -> str:
    """从 PDF 提取全文文本

    Args:
        filepath: PDF 文件路径
        max_pages: 最大提取页数，None 表示全部提取

    Returns:
        提取的文本内容
    """
    doc = fitz.open(filepath)
    text_parts = []

    page_count = len(doc)
    if max_pages:
        page_count = min(page_count, max_pages)

    for page_num in range(page_count):
        page = doc[page_num]
        text = page.get_text("text")
        if text.strip():
            text_parts.append(f"--- Page {page_num + 1} ---\n{text}")

    doc.close()
    return "\n\n".join(text_parts)


def extract_pdf_metadata(filepath: str) -> dict:
    """提取 PDF 元数据

    Args:
        filepath: PDF 文件路径

    Returns:
        包含标题、作者等元数据的字典
    """
    doc = fitz.open(filepath)
    metadata = doc.metadata or {}
    page_count = len(doc)

    # 尝试从第一页提取标题（按字号，支持跨行标题）
    first_page = doc[0]
    first_text = first_page.get_text("text")
    lines = [line.strip() for line in first_text.split("\n") if line.strip()]
    title_guess = _extract_title_from_first_page(first_page) or (
        lines[0] if lines else Path(filepath).stem
    )

    # 年份优先级：arXiv 页眉日期（真实投稿年）> 首页文本年份 > PDF 创建时间（常为下载时间）
    year = _extract_year_from_arxiv_header(first_text)
    if not year:
        year = _extract_year_from_text(first_text)
    if not year:
        year = _extract_year_from_date(metadata.get("creationDate", ""))

    author = metadata.get("author", "")
    if not author:
        author = _extract_authors_from_first_page(first_text)

    doc.close()

    return {
        "title": metadata.get("title", "") or title_guess,
        "author": author,
        "subject": metadata.get("subject", ""),
        "page_count": page_count,
        "creation_date": metadata.get("creationDate", ""),
        "year": year,
    }


def get_page_count(filepath: str) -> int:
    doc = fitz.open(filepath)
    count = len(doc)
    doc.close()
    return count


def save_uploaded_pdf(upload_file, target_dir: str) -> str:
    """保存上传的 PDF 文件到目标目录

    Args:
        upload_file: Streamlit UploadedFile 对象
        target_dir: 目标存储目录

    Returns:
        保存后的文件路径
    """
    target_path = Path(target_dir) / upload_file.name
    # 如果同名文件存在，添加后缀避免覆盖
    if target_path.exists():
        stem = target_path.stem
        suffix = target_path.suffix
        counter = 1
        while target_path.exists():
            target_path = Path(target_dir) / f"{stem}_{counter}{suffix}"
            counter += 1

    with open(target_path, "wb") as f:
        f.write(upload_file.getbuffer())

    return str(target_path)
