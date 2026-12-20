# -*- coding: utf-8 -*-
"""为缺失的三方依赖安装空壳，让测试套件在「裸环境」里也能跑。

背景：本项目的运行依赖（langgraph / openai / chromadb / PyMuPDF 等）
只在 Docker 镜像里安装。本地想跑一小部分纯逻辑测试时，模块级 import
会因为缺少这些包而直接失败，导致测试无法收集。

策略：**只补缺失的**。``import`` 成功的包一律不动，因此在装齐依赖的
CI / Docker 环境里本模块是彻底的 no-op，不存在「用假实现掩盖真问题」的风险。

其中 ``langgraph.graph`` 的空壳是**可执行的**：按 ``add_edge`` 顺序依次
调用节点并合并返回的局部状态，因此依赖图执行的测试（抽取/对比流水线）
在裸环境下也能真实跑通。

用法：在 ``tests/conftest.py`` 顶部调用 :func:`install_stubs`。
"""
from __future__ import annotations

import sys
import types

START = "__start__"
END = "__end__"


class _StubModule(types.ModuleType):
    """缺失依赖的空壳模块：任何属性访问都返回一个新建的空类。"""

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        # 接受任意构造参数，并记录为属性：让 `client = OpenAI(api_key=..., base_url=...)`
        # 这类代码在缺库环境下也能跑通并被断言。
        def _init(self, *args, **kwargs):
            self.args = args
            for key, val in kwargs.items():
                setattr(self, key, val)

        value = type(name, (), {"__init__": _init})
        setattr(self, name, value)
        return value


class _StubAPIError(Exception):
    """openai.APIError 的替身。"""


class _StubAPIStatusError(_StubAPIError):
    """openai.APIStatusError 的替身：从 response 推导 status_code。

    重试判定依赖 ``exc.status_code >= 500``，所以必须还原这个属性，
    否则 4xx 会被误判为可重试。
    """

    def __init__(self, *args, response=None, body=None, **kwargs):
        super().__init__(*args)
        self.response = response
        self.body = body
        self.status_code = getattr(response, "status_code", None)
        for key, val in kwargs.items():
            setattr(self, key, val)


class _StubAPIConnectionError(_StubAPIError):
    """连接错误：可重试。"""


class _StubAPITimeoutError(_StubAPIConnectionError):
    """超时错误：可重试。"""


class _StubRateLimitError(_StubAPIStatusError):
    """限流：可重试。"""


class _StubBadRequestError(_StubAPIStatusError):
    """400：不可重试。"""


class _StubAuthenticationError(_StubAPIStatusError):
    pass


class _StubPermissionDeniedError(_StubAPIStatusError):
    pass


class _StubNotFoundError(_StubAPIStatusError):
    pass


class _StubInternalServerError(_StubAPIStatusError):
    pass


def _stub(name: str, **attrs) -> None:
    if name in sys.modules:
        return
    try:
        __import__(name)
        return
    except Exception:
        pass
    module = _StubModule(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module


def _stub_package(prefix: str) -> None:
    """为一整个包（含任意深度的子模块）安装空壳。

    用于 ``cryptography`` 这类「只在支付链路用到、但被路由模块级导入」的
    重型依赖：``from cryptography.hazmat.primitives import hashes`` 需要
    每一层子模块都存在，逐个 ``_stub`` 太啰嗦。
    """
    try:
        __import__(prefix)
        return
    except Exception:
        pass

    import importlib.abc
    import importlib.util

    class _StubLoader(importlib.abc.Loader):
        def create_module(self, spec):
            return _StubModule(spec.name)

        def exec_module(self, module):
            pass

    class _StubFinder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == prefix or fullname.startswith(prefix + "."):
                # is_package=True 才会生成 __path__，否则子模块无法继续导入
                return importlib.util.spec_from_loader(
                    fullname, _StubLoader(), is_package=True
                )
            return None

    if not any(type(f).__name__ == "_StubFinder" for f in sys.meta_path):
        sys.meta_path.insert(0, _StubFinder())


class _GraphView:
    """模拟 ``CompiledGraph.get_graph()`` 的返回值。"""

    def __init__(self, nodes: dict):
        self.nodes = nodes


class _CompiledGraph:
    """按边顺序串行执行节点的最小 StateGraph 实现。"""

    MAX_STEPS = 200

    def __init__(self, nodes: dict, edges: dict):
        self._nodes = nodes
        self._edges = edges

    def get_graph(self):
        return _GraphView(self._nodes)

    def invoke(self, state, *_args, **_kwargs):
        current = dict(state or {})
        node = self._edges.get(START)
        steps = 0
        while node is not None and node != END and steps < self.MAX_STEPS:
            steps += 1
            fn = self._nodes.get(node)
            if fn is None:
                break
            update = fn(dict(current))
            if isinstance(update, dict):
                current.update(update)
            node = self._edges.get(node)
        return current


class _StateGraph:
    def __init__(self, *_args, **_kwargs):
        self._nodes: dict = {}
        self._edges: dict = {}

    def add_node(self, name, fn=None, **_kwargs):
        self._nodes[name] = fn
        return self

    def add_edge(self, src, dst, **_kwargs):
        self._edges[src] = dst
        return self

    def compile(self):
        return _CompiledGraph(self._nodes, self._edges)


def _make_jwt_stub() -> dict:
    """最小可用的 HS256 JWT 实现（仅标准库）。

    PyJWT 只在认证链路上用到。网络受限的裸环境里 pip 装不了时，
    给一个**行为兼容**的实现，让 token 的签发 / 验签 / 过期语义真实可用，
    而不是返回假值导致认证测试全线 401。
    """
    import base64
    import hashlib
    import hmac
    import json
    import time as _time

    class InvalidTokenError(Exception):
        pass

    class ExpiredSignatureError(InvalidTokenError):
        pass

    class InvalidSignatureError(InvalidTokenError):
        pass

    def _b64e(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    def _b64d(text: str) -> bytes:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))

    def _json_default(obj):
        # PyJWT 会把 datetime 转成 Unix 时间戳
        if hasattr(obj, "timestamp"):
            return obj.timestamp()
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

    def encode(payload, key, algorithm="HS256", headers=None, **_kwargs):
        key_bytes = key.encode() if isinstance(key, str) else key
        header = {"alg": algorithm, "typ": "JWT"}
        header.update(headers or {})
        segments = [
            _b64e(json.dumps(header, separators=(",", ":")).encode()),
            _b64e(
                json.dumps(payload, separators=(",", ":"), default=_json_default).encode()
            ),
        ]
        signing_input = ".".join(segments).encode()
        segments.append(_b64e(hmac.new(key_bytes, signing_input, hashlib.sha256).digest()))
        return ".".join(segments)

    def decode(token, key, algorithms=None, options=None, **_kwargs):
        key_bytes = key.encode() if isinstance(key, str) else key
        options = options or {}
        try:
            head_s, body_s, sig_s = token.split(".")
        except ValueError as exc:
            raise InvalidTokenError("Not enough segments") from exc
        signing_input = f"{head_s}.{body_s}".encode()
        expected = hmac.new(key_bytes, signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64d(sig_s)):
            raise InvalidSignatureError("Signature verification failed")
        payload = json.loads(_b64d(body_s))
        exp = payload.get("exp")
        if options.get("verify_exp", True) and exp is not None and float(exp) < _time.time():
            raise ExpiredSignatureError("Signature has expired")
        return payload

    return {
        "encode": encode,
        "decode": decode,
        "InvalidTokenError": InvalidTokenError,
        "ExpiredSignatureError": ExpiredSignatureError,
        "InvalidSignatureError": InvalidSignatureError,
        "PyJWTError": InvalidTokenError,
    }


class _Limiter:
    """slowapi.Limiter 的空壳：装饰器直通。"""

    def __init__(self, *args, **kwargs):
        pass

    def limit(self, *_args, **_kwargs):
        def decorator(fn):
            return fn

        return decorator

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def install_stubs() -> None:
    """幂等地为缺失依赖安装空壳。"""
    _stub("dotenv", load_dotenv=lambda *a, **k: None)
    # OpenAI 客户端类交给 _StubModule.__getattr__ 生成（接受任意构造参数），
    # 这样 `OpenAI(api_key=..., base_url=...)` 在缺库环境下也能被断言。
    # 各类异常必须显式映射为 Exception 子类，否则测试里 `raise BadRequestError(...)`
    # 会因「不是 BaseException 子类」而失败。
    _stub(
        "openai",
        APIError=_StubAPIError,
        APIStatusError=_StubAPIStatusError,
        APIConnectionError=_StubAPIConnectionError,
        APITimeoutError=_StubAPITimeoutError,
        RateLimitError=_StubRateLimitError,
        BadRequestError=_StubBadRequestError,
        AuthenticationError=_StubAuthenticationError,
        PermissionDeniedError=_StubPermissionDeniedError,
        NotFoundError=_StubNotFoundError,
        ConflictError=_StubAPIStatusError,
        UnprocessableEntityError=_StubAPIStatusError,
        InternalServerError=_StubInternalServerError,
    )
    _stub("chromadb")
    _stub("fitz", open=lambda *a, **k: None)
    _stub("jwt", **_make_jwt_stub())
    _stub("bcrypt", hashpw=lambda *a, **k: b"", gensalt=lambda *a, **k: b"")
    _stub("langgraph")
    _stub("langgraph.graph", StateGraph=_StateGraph, START=START, END=END)
    _stub("langchain_core")

    _stub("slowapi", Limiter=_Limiter)
    _stub("slowapi.util", get_remote_address=lambda *a, **k: "127.0.0.1")
    _stub("slowapi.errors", RateLimitExceeded=Exception)
    _stub("slowapi.extension", Limiter=_Limiter)

    # 支付链路在路由模块级导入 cryptography，缺它整个 backend.main 都起不来
    _stub_package("cryptography")
