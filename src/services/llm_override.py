# -*- coding: utf-8 -*-
"""用户自带 LLM 配置（BYOK，Bring Your Own Key）。

工作方式：前端把用户自己的 ``api_key`` / ``base_url`` / ``model`` 放在请求头
（``X-LLM-Key`` / ``X-LLM-Base-URL`` / ``X-LLM-Model``）里随每个请求发送，
后端**只在本次请求内**使用：不落库、不写日志、不写进缓存键的明文。
请求结束上下文自动还原。

安全要点（托管场景务必保留）：

1. 只允许 ``http`` / ``https``；
2. 拒绝私网 / 回环 / 链路本地 / 保留地址——否则用户填一个
   ``http://169.254.169.254/latest/meta-data``，你的服务器就会替他去请求
   云厂商元数据，这是最经典的 SSRF 跳板；
3. 可选主机白名单 ``LLM_ALLOWED_HOSTS``（逗号分隔）。配置后只放行其中的域名
   （含子域）。自部署可以留空表示不限制；**托管版建议显式配置**为常见厂商域名。

已知残余风险：本模块不做 DNS 解析，因此「解析到私网的公网域名」拦不住。
真正的兜底是出口防火墙 / 安全组，这里只做应用层的第一道拦截。
"""
from __future__ import annotations

import ipaddress
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from urllib.parse import urlparse

#: 请求级覆盖的上下文变量。默认 None 表示使用服务端配置。
_current_override: ContextVar["LLMOverride | None"] = ContextVar(
    "llm_override", default=None
)

_MAX_KEY_LEN = 512
_MAX_URL_LEN = 512
_MAX_MODEL_LEN = 128

#: 明确禁止的主机名（云元数据 / 本地回环别名）
_BLOCKED_HOSTS = {
    "localhost",
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
}

#: 命中这些后缀视为内网主机名
_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa")

_MODEL_RE = re.compile(r"^[A-Za-z0-9._:/@\-]{1,%d}$" % _MAX_MODEL_LEN)


class LLMOverrideError(ValueError):
    """用户提供的 LLM 配置非法（前端应展示为 400）。"""


@dataclass(frozen=True)
class LLMOverride:
    """一次请求内生效的 LLM 连接参数。"""

    api_key: str
    base_url: str
    model: str = ""
    #: 向量模型名。多数厂商的 embedding 模型与对话模型不同名，
    #: 留空则回退到服务端 EMBEDDING_MODEL。
    embedding_model: str = ""


def allowed_hosts() -> list[str]:
    """读取 ``LLM_ALLOWED_HOSTS``（逗号分隔，大小写不敏感）。空列表 = 不限制。"""
    raw = os.getenv("LLM_ALLOWED_HOSTS", "")
    return [h.strip().lower() for h in raw.split(",") if h.strip()]


def _is_blocked_ip(ip) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _assert_safe_base_url(base_url: str) -> None:
    if len(base_url) > _MAX_URL_LEN:
        raise LLMOverrideError(f"base_url 过长（上限 {_MAX_URL_LEN} 字符）")
    if any(ch.isspace() for ch in base_url):
        raise LLMOverrideError("base_url 不能包含空白字符")

    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https"):
        raise LLMOverrideError("base_url 只支持 http / https")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise LLMOverrideError("base_url 缺少主机名")

    # 1) 字面量 IP：直接判断是否属于内网段
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and _is_blocked_ip(ip):
        raise LLMOverrideError(f"base_url 指向内网或保留地址（{host}），不允许访问")

    # 2) 主机名黑名单
    if host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_SUFFIXES):
        raise LLMOverrideError(f"base_url 主机名被禁止（{host}）")

    # 3) 可选白名单
    whitelist = allowed_hosts()
    if whitelist and not any(host == h or host.endswith("." + h) for h in whitelist):
        raise LLMOverrideError(
            "base_url 不在允许的厂商域名内（由 LLM_ALLOWED_HOSTS 控制）"
        )


def _assert_safe_api_key(api_key: str) -> None:
    if len(api_key) > _MAX_KEY_LEN:
        raise LLMOverrideError(f"API Key 过长（上限 {_MAX_KEY_LEN} 字符）")
    if any(ch.isspace() for ch in api_key):
        raise LLMOverrideError("API Key 不能包含空白字符")


def parse_override(
    api_key: str | None,
    base_url: str | None,
    model: str | None,
    embedding_model: str | None = None,
) -> LLMOverride | None:
    """解析并校验请求头里的 BYOK 配置。

    三个值全空 → 返回 ``None``（使用服务端配置）。
    提供任意一个 → 必须同时提供 ``api_key`` 与 ``base_url``；
    ``model`` 可省略，省略时回退到服务端该 provider 的默认模型。
    """
    api_key = (api_key or "").strip()
    base_url = (base_url or "").strip()
    model = (model or "").strip()
    embedding_model = (embedding_model or "").strip()

    if not api_key and not base_url and not model and not embedding_model:
        return None

    if not api_key:
        raise LLMOverrideError("缺少 API Key")
    if not base_url:
        raise LLMOverrideError("缺少 base_url")

    _assert_safe_api_key(api_key)
    _assert_safe_base_url(base_url)

    if model and not _MODEL_RE.match(model):
        raise LLMOverrideError("模型名称含非法字符（只允许字母、数字、. _ : / @ -）")
    if embedding_model and not _MODEL_RE.match(embedding_model):
        raise LLMOverrideError("向量模型名称含非法字符（只允许字母、数字、. _ : / @ -）")

    return LLMOverride(
        api_key=api_key,
        base_url=base_url.rstrip("/"),
        model=model,
        embedding_model=embedding_model,
    )


def get_current_override() -> LLMOverride | None:
    """当前请求上下文中的覆盖配置；没有则返回 None。"""
    return _current_override.get()


def set_current_override(override: LLMOverride | None):
    """设置上下文变量，返回可用于还原的 token（供中间件使用）。"""
    return _current_override.set(override)


def reset_current_override(token) -> None:
    _current_override.reset(token)


@contextmanager
def use_override(override: LLMOverride | None):
    """上下文管理器：块内生效，退出后自动还原。"""
    token = _current_override.set(override)
    try:
        yield
    finally:
        _current_override.reset(token)
