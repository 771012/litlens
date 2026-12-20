# -*- coding: utf-8 -*-
"""论文内容签名 - 论文级缓存的统一失效依据

标题/文件大小/结构化抽取结果任一变化都会改变签名，
从而使该论文的检索片段缓存、档案缓存、对比列缓存同时失效。
"""
import hashlib
import json

from src.services.database import get_paper_by_id, get_extraction


def paper_signature(paper_id: str) -> str:
    """返回论文内容签名的前 16 位十六进制串；异常时返回占位值（fail-open）。"""
    try:
        paper = get_paper_by_id(paper_id)
        if not paper:
            return "missing"
        parts = [str(paper.get("title") or ""), str(paper.get("file_size") or "")]
        extraction = get_extraction(paper_id)
        if extraction:
            parts.append(json.dumps(extraction, ensure_ascii=False, sort_keys=True))
        raw = "|".join(parts).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]
    except Exception:
        return "err"
