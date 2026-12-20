# -*- coding: utf-8 -*-
"""论文级档案（digest）服务 - 方案 B

每篇论文首次被对比时，用其检索 chunks 生成一份紧凑档案并落库；
之后任何包含该论文的对比直接用档案替代原始 chunks，节省 token。
档案以中性标签 X 生成（片段编号形如 [X1]），因此可被任意论文集合复用，
拼装报告时由调用方重写为当前集合的标签。档案按内容签名校验，论文内容变化即失效。
所有失败均 fail-open，不影响正常对比。
"""
import logging

from src.config import PAPER_PROFILE_ENABLED
from src.domains import get_domain
from src.services.database import get_paper_profile, save_paper_profile
from src.services.llm_client import chat_completion
from src.services.data_flow_monitor import data_flow_monitor
from src.services.paper_signature import paper_signature

logger = logging.getLogger(__name__)

NEUTRAL_LABEL = "X"

# 论文档案 prompt 由领域包提供（domains/<name>/prompts/profile.<lang>.md）
_domain = get_domain()
PROFILE_PROMPT = _domain.profile_prompt(_domain.default_lang)
PROFILE_PROMPT_EN = _domain.profile_prompt("en")


def format_chunks(chunks: list[dict]) -> str:
    """把某篇论文的 chunks 格式化为带编号的文本。"""
    lines = []
    for c in chunks:
        cid = c.get("citation_id", "")
        query = c.get("query", "")
        text = c.get("text", "")
        prefix = f"(检索主题: {query})" if query else ""
        lines.append(f"[{cid}] {prefix}" + chr(10) + text)
    return (chr(10) * 2).join(lines)


def build_paper_digest(
    paper_id: str, user_id: str, chunks: list, lang: str = "zh", signature: str = ""
) -> str:
    """为论文生成紧凑档案（一次 LLM 调用）。失败返回空字符串（fail-open）。

    chunks 需带中性引用编号（如 [X1]），档案因而与论文所属集合无关。
    """
    if not signature:
        signature = paper_signature(paper_id)
    formatted = format_chunks(chunks)
    if not formatted.strip():
        return ""
    system_prompt = PROFILE_PROMPT_EN if lang == "en" else PROFILE_PROMPT
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": "## 论文 " + NEUTRAL_LABEL + " 的检索片段" + chr(10) * 2 + formatted,
        },
    ]
    try:
        digest = chat_completion(messages, temperature=0.1, flow="profile")
        digest = (digest or "").strip()
        if digest:
            save_paper_profile(paper_id, user_id, digest, signature)
            data_flow_monitor.record("paper_profile", "build", user_id=user_id, detail=paper_id)
        return digest
    except Exception as exc:
        logger.warning(f"Paper digest build failed (fail-open): {exc}")
        return ""


def resolve_paper_context(
    paper_id: str,
    user_id: str,
    chunks: list,
    lang: str = "zh",
    signature: str = "",
) -> tuple:
    """解析某篇论文在对比上下文中的呈现方式。

    已缓存档案（签名一致）→ 返回 (档案文本, True)
    否则 → 返回 (完整 chunks 文本, False)，并同步生成档案落库（方案 A：首次同步）。
    返回的文本使用中性编号 [Xn]，调用方按当前集合标签重写。
    """
    if PAPER_PROFILE_ENABLED:
        if not signature:
            signature = paper_signature(paper_id)
        cached = get_paper_profile(paper_id, signature)
        if cached:
            data_flow_monitor.record("paper_profile", "hit", user_id=user_id, detail=paper_id)
            return cached, True
        build_paper_digest(paper_id, user_id, chunks, lang=lang, signature=signature)
    return format_chunks(chunks), False
