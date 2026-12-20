# -*- coding: utf-8 -*-
"""LLM API 客户端 - 兼容 OpenAI/DeepSeek/Kimi 等"""
import time
import logging
from openai import OpenAI, RateLimitError, APIConnectionError, APITimeoutError, APIStatusError
from typing import Generator

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.config import (
    LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
    LLM_TEMPERATURE, LLM_MAX_TOKENS,
    EXTRACTION_API_KEY, EXTRACTION_BASE_URL, EXTRACTION_MODEL,
    COMPARISON_API_KEY, COMPARISON_BASE_URL, COMPARISON_MODEL,
    LLM_CACHE_ENABLED, LLM_CACHE_FLOWS,
)
from src.services.performance_monitor import monitor
from src.services.data_flow_monitor import data_flow_monitor
from src.services.llm_override import LLMOverride, get_current_override
from src.services.llm_cache import (
    build_cache_key,
    get_cached_response,
    set_cached_response,
    record_hit,
    delete_cached_response,
)

logger = logging.getLogger(__name__)

# 默认超时 120 秒
DEFAULT_TIMEOUT = 120

# LLM 调用重试（限流 / 网络 / 5xx 指数退避）
LLM_MAX_RETRIES = 3
LLM_RETRY_BASE_DELAY = 1.0


def _is_retryable(exc: Exception) -> bool:
    """判断异常是否值得重试（限流 / 网络 / 5xx）"""
    if isinstance(exc, (RateLimitError, APIConnectionError, APITimeoutError)):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code >= 500:
        return True
    return False


def _retry_delay(attempt: int) -> float:
    """指数退避 + 轻微抖动"""
    import random
    return min(LLM_RETRY_BASE_DELAY * (2 ** attempt), 8.0) + random.uniform(0, 0.5)


def _estimate_tokens(text) -> int:
    """粗略估算 token 数（CJK 约 1 token/字，其他约 4 字符/token），
    用于 API 未返回 usage 时估算缓存节省量。"""
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return cjk + other // 4 + 1


def _resolve_provider(provider=None, override: "LLMOverride | None" = None) -> tuple:
    """返回 (api_key, base_url, model)。

    provider: 服务端配置的供应商路由（default/extraction/comparison）。
    override: 调用方显式传入的 BYOK 配置；为 None 时回退到**当前请求上下文**
              里的覆盖值（由中间件从请求头解析），再回退到服务端全局配置。
    """
    ov = override if override is not None else get_current_override()
    cfg_key, cfg_base_url, cfg_model = _resolve_configured(provider)
    if ov is None:
        return cfg_key, cfg_base_url, cfg_model
    # 用户只填了 key/base_url 时，模型回退到服务端该 provider 的默认模型
    return (ov.api_key, ov.base_url, ov.model or cfg_model)


def _resolve_configured(provider=None) -> tuple:
    """返回服务端配置的 (api_key, base_url, model)；provider=None 等价 'default'"""
    provider = provider or "default"
    if provider == "extraction":
        return (
            EXTRACTION_API_KEY or LLM_API_KEY,
            EXTRACTION_BASE_URL or LLM_BASE_URL,
            EXTRACTION_MODEL or LLM_MODEL,
        )
    if provider == "comparison":
        return (
            COMPARISON_API_KEY or LLM_API_KEY,
            COMPARISON_BASE_URL or LLM_BASE_URL,
            COMPARISON_MODEL or LLM_MODEL,
        )
    return (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL)


def get_client(
    timeout: int = None, provider: str = None, override: "LLMOverride | None" = None
) -> OpenAI:
    api_key, base_url, _ = _resolve_provider(provider, override)
    if not api_key or not base_url:
        # 单机/开源版最常见的情况：用户还没在「模型配置」里填自己的 Key
        raise ValueError(
            "尚未配置 LLM：请在左下角「模型配置」中填入你自己的 API Key 与接口地址"
            "（服务端也可以通过 LLM_API_KEY / LLM_BASE_URL 统一配置）"
        )
    return OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout or DEFAULT_TIMEOUT,
    )


def chat_completion(
    messages: list[dict],
    temperature: float = None,
    max_tokens: int = None,
    model: str = None,
    timeout: int = None,
    provider: str = None,
    flow: str = "general",
    response_format: dict = None,
    override: "LLMOverride | None" = None,
) -> str:
    """调用 LLM 获取完整回复（带性能追踪与自动重试）

    Args:
        messages: OpenAI 消息列表
        temperature: 采样温度
        max_tokens: 最大 token 数
        model: 模型名称
        timeout: 超时秒数
        provider: 供应商路由（default/extraction/comparison），None 等价 default
        flow: 业务流程标识（chat/extraction/comparison/eval/...），用于数据流监控
        response_format: OpenAI response_format 参数（如 {"type": "json_object"}），None 不传

    Returns:
        LLM 回复文本
    """
    _api_key, base_url, cfg_model = _resolve_provider(provider, override)
    client = get_client(timeout=timeout, provider=provider, override=override)
    model_name = model or cfg_model

    # --- LLM 响应缓存（命中直接复用，节省 token）---
    cache_key = None
    if LLM_CACHE_ENABLED and flow in LLM_CACHE_FLOWS:
        effective_temperature = temperature if temperature is not None else LLM_TEMPERATURE
        # base_url 一并进缓存键：BYOK 下不同厂商可能用同名模型，避免串结果
        cache_key = build_cache_key(
            model_name, effective_temperature, messages, response_format,
            base_url=base_url,
        )
        cached = get_cached_response(cache_key)
        if cached:
            if (cached.get("response") or "").strip():
                record_hit(cache_key)
                saved = int(cached["est_input_tokens"]) + int(cached["est_output_tokens"])
                data_flow_monitor.record(
                    "llm_cache", "hit", detail=f"saved_tokens={saved}",
                    status="success", duration_ms=0,
                )
                logger.info("LLM cache hit flow=%s model=%s saved_tokens=%d", flow, model_name, saved)
                return cached["response"]
            # 空响应属于无效缓存：直接作废，按未命中处理，避免后续请求反复复用错误结果
            logger.warning("Discard blank LLM cache entry flow=%s model=%s", flow, model_name)
            delete_cached_response(cache_key)

    start_time = time.time()
    try:
        for attempt in range(LLM_MAX_RETRIES + 1):
            try:
                create_kwargs = {
                    "model": model_name,
                    "messages": messages,
                    "temperature": temperature if temperature is not None else LLM_TEMPERATURE,
                    "max_tokens": max_tokens or LLM_MAX_TOKENS,
                }
                if response_format is not None:
                    create_kwargs["response_format"] = response_format
                response = client.chat.completions.create(**create_kwargs)
                duration = time.time() - start_time

                # 获取 token 使用量
                input_tokens = 0
                output_tokens = 0
                if hasattr(response, 'usage') and response.usage:
                    input_tokens = getattr(response.usage, "prompt_tokens", 0) or 0
                    output_tokens = getattr(response.usage, "completion_tokens", 0) or 0
                else:
                    input_tokens = _estimate_tokens(
                        "".join((m.get("content") or "") for m in messages)
                    )
                tokens = input_tokens + output_tokens

                # 记录性能指标
                monitor.record_llm_call(
                    model=model_name,
                    duration=duration,
                    tokens=tokens,
                    cost=0.0,
                    is_error=False
                )
                data_flow_monitor.record_llm(
                    source_flow=flow,
                    model=model_name,
                    duration_ms=duration * 1000,
                    tokens=tokens,
                    cost=0.0,
                    is_error=False,
                )

                content = response.choices[0].message.content
                if cache_key:
                    if not output_tokens:
                        output_tokens = _estimate_tokens(content)
                    if (content or "").strip():
                        set_cached_response(
                            cache_key, model_name, flow, content,
                            input_tokens=input_tokens, output_tokens=output_tokens,
                        )
                        data_flow_monitor.record(
                            "llm_cache", "miss", detail="cached",
                            status="success", duration_ms=duration * 1000,
                        )
                    else:
                        logger.warning("Skip caching blank LLM response flow=%s model=%s", flow, model_name)
                return content

            except Exception as e:
                if not _is_retryable(e) or attempt >= LLM_MAX_RETRIES:
                    raise
                delay = _retry_delay(attempt)
                logger.warning(
                    f"LLM API 调用失败（第 {attempt + 1} 次）：{delay:.1f}s 后重试 - {e}"
                )
                time.sleep(delay)
    except Exception as e:
        duration = time.time() - start_time
        monitor.record_llm_call(
            model=model_name,
            duration=duration,
            tokens=0,
            cost=0.0,
            is_error=True
        )
        data_flow_monitor.record_llm(
            source_flow=flow,
            model=model_name,
            duration_ms=duration * 1000,
            tokens=0,
            cost=0.0,
            is_error=True,
        )
        logger.error(f"LLM API 调用失败: {e}")
        raise


def chat_completion_stream(
    messages: list[dict],
    temperature: float = None,
    max_tokens: int = None,
    model: str = None,
    timeout: int = None,
    provider: str = None,
    flow: str = "general",
    override: "LLMOverride | None" = None,
) -> Generator[str, None, None]:
    """调用 LLM 获取流式回复（连接阶段自动重试，已输出内容后不再重试）

    Args:
        messages: OpenAI 消息列表
        temperature: 采样温度
        max_tokens: 最大 token 数
        model: 模型名称
        timeout: 超时秒数
        provider: 供应商路由（default/extraction/comparison），None 等价 default
        flow: 业务流程标识（chat/extraction/comparison/eval/...），用于数据流监控

    Yields:
        逐块文本内容
    """
    _api_key, _base_url, cfg_model = _resolve_provider(provider, override)
    client = get_client(timeout=timeout, provider=provider, override=override)
    model_name = model or cfg_model

    start_time = time.time()
    emitted = False
    try:
        for attempt in range(LLM_MAX_RETRIES + 1):
            try:
                stream = client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=temperature if temperature is not None else LLM_TEMPERATURE,
                    max_tokens=max_tokens or LLM_MAX_TOKENS,
                    stream=True,
                )
                for chunk in stream:
                    if chunk.choices and len(chunk.choices) > 0:
                        if chunk.choices[0].delta and chunk.choices[0].delta.content:
                            emitted = True
                            yield chunk.choices[0].delta.content
                return
            except Exception as e:
                if emitted or not _is_retryable(e) or attempt >= LLM_MAX_RETRIES:
                    raise
                delay = _retry_delay(attempt)
                logger.warning(
                    f"LLM 流式连接失败（第 {attempt + 1} 次），{delay:.1f}s 后重试: {e}"
                )
                time.sleep(delay)
    except Exception as e:
        duration = time.time() - start_time
        monitor.record_llm_call(
            model=model_name,
            duration=duration,
            tokens=0,
            cost=0.0,
            is_error=True
        )
        data_flow_monitor.record_llm(
            source_flow=flow,
            model=model_name,
            duration_ms=duration * 1000,
            tokens=0,
            cost=0.0,
            is_error=True,
        )
        logger.error(f"LLM 流式 API 调用失败: {e}")
        raise
