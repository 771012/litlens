# -*- coding: utf-8 -*-
"""后端双语支持：错误消息按请求语言返回（默认中文，请求 lang=en 或 Accept-Language 为英文时返回英文）"""
from fastapi import HTTPException, Request

_LANG_ZH = "zh"
_LANG_EN = "en"


def get_lang(request) -> str:
    """解析请求语言：优先 lang 查询参数，其次 Accept-Language 头，默认中文。"""
    try:
        raw = request.query_params.get("lang")
        if raw:
            raw = raw.strip().lower()
            if raw.startswith("en"):
                return _LANG_EN
            if raw.startswith("zh"):
                return _LANG_ZH
        accept = request.headers.get("accept-language", "")
        if accept:
            first = accept.split(",")[0].strip().lower()
            if first.startswith("en"):
                return _LANG_EN
            if first.startswith("zh"):
                return _LANG_ZH
    except Exception:
        pass
    return _LANG_ZH


def api_error(request, status_code: int, zh: str, en: str) -> HTTPException:
    """按请求语言构造 HTTPException。request 可传 Request 对象或已解析的 lang 字符串。"""
    lang = get_lang(request) if not isinstance(request, str) else request
    detail = en if lang == _LANG_EN else zh
    return HTTPException(status_code=status_code, detail=detail)