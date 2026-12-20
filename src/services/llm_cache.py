# -*- coding: utf-8 -*-
"""LLM 响应缓存 - 内容哈希 + SQLite 持久化

对相同请求（model + temperature + messages 全文）缓存 LLM 输出，
命中直接复用，节省 token 费用。缓存键为内容哈希，论文内容或 schema
变化时自动产生新键，无需手动失效。所有读写失败均 fail-open，
绝不影响正常 LLM 调用。
"""
import hashlib
import json
import logging
import sqlite3
import time
from datetime import datetime

from src.config import DB_PATH, LLM_CACHE_TTL_SECONDS

logger = logging.getLogger(__name__)

_CACHE_TABLE = "llm_response_cache"
_CREATE_SQL = f"""
CREATE TABLE IF NOT EXISTS {_CACHE_TABLE} (
    cache_key TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    flow TEXT NOT NULL,
    response TEXT NOT NULL,
    est_input_tokens INTEGER DEFAULT 0,
    est_output_tokens INTEGER DEFAULT 0,
    hits INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _ensure_table() -> None:
    conn = _connect()
    try:
        conn.execute(_CREATE_SQL)
        conn.commit()
    finally:
        conn.close()


def build_cache_key(
    model: str, temperature, messages: list, response_format: dict = None,
    base_url: str = None,
) -> str:
    """根据 model + temperature + messages 全文 + response_format + base_url 构建缓存键。

    ``base_url`` 用于区分「同名模型、不同厂商」：BYOK 场景下用户可能用
    ``gpt-4`` 但接到不同网关，不加这一维会串结果。
    """
    payload = {
        "model": model,
        "temperature": temperature,
        "messages": messages,
        "response_format": response_format,
    }
    if base_url:
        payload["base_url"] = base_url
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _is_expired(created_at: str) -> bool:
    try:
        created_ts = datetime.fromisoformat(created_at).timestamp()
        return (time.time() - created_ts) > LLM_CACHE_TTL_SECONDS
    except Exception:
        return False


def get_cached_response(cache_key: str) -> dict | None:
    """读取缓存响应；未命中或过期返回 None。失败时 fail-open 返回 None。"""
    try:
        _ensure_table()
        conn = _connect()
        try:
            row = conn.execute(
                f"SELECT response, est_input_tokens, est_output_tokens, created_at "
                f"FROM {_CACHE_TABLE} WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        finally:
            conn.close()
        if not row or _is_expired(row["created_at"]):
            return None
        return {
            "response": row["response"],
            "est_input_tokens": row["est_input_tokens"],
            "est_output_tokens": row["est_output_tokens"],
        }
    except Exception as exc:
        logger.warning(f"LLM cache read failed (fail-open): {exc}")
        return None


def set_cached_response(
    cache_key: str,
    model: str,
    flow: str,
    response: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> None:
    """写入缓存；同键覆盖。失败时 fail-open 静默跳过。"""
    try:
        _ensure_table()
        now = datetime.now().isoformat()
        conn = _connect()
        try:
            conn.execute(
                f"INSERT INTO {_CACHE_TABLE} "
                f"(cache_key, model, flow, response, est_input_tokens, est_output_tokens, "
                f"hits, created_at, updated_at) "
                f"VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?) "
                f"ON CONFLICT(cache_key) DO UPDATE SET "
                f"response = excluded.response, "
                f"est_input_tokens = excluded.est_input_tokens, "
                f"est_output_tokens = excluded.est_output_tokens, "
                f"updated_at = excluded.updated_at",
                (cache_key, model, flow, response, input_tokens, output_tokens, now, now),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning(f"LLM cache write failed (fail-open): {exc}")


def record_hit(cache_key: str) -> None:
    """命中时累计命中次数。失败时 fail-open 静默跳过。"""
    try:
        conn = _connect()
        try:
            conn.execute(
                f"UPDATE {_CACHE_TABLE} SET hits = hits + 1, updated_at = ? "
                f"WHERE cache_key = ?",
                (datetime.now().isoformat(), cache_key),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning(f"LLM cache hit record failed (fail-open): {exc}")


def delete_cached_response(cache_key: str) -> bool:
    """删除指定缓存条目（如无效的空响应）；失败时 fail-open 返回 False。"""
    try:
        _ensure_table()
        conn = _connect()
        try:
            cursor = conn.execute(
                f"DELETE FROM {_CACHE_TABLE} WHERE cache_key = ?", (cache_key,)
            )
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()
    except Exception as exc:
        logger.warning(f"LLM cache delete failed (fail-open): {exc}")
        return False


def clear_cache(flow: str | None = None) -> int:
    """清空缓存（运维/测试用）。可按 flow 过滤，返回删除行数。"""
    try:
        _ensure_table()
        conn = _connect()
        try:
            if flow:
                cursor = conn.execute(f"DELETE FROM {_CACHE_TABLE} WHERE flow = ?", (flow,))
            else:
                cursor = conn.execute(f"DELETE FROM {_CACHE_TABLE}")
            conn.commit()
            return cursor.rowcount
        finally:
            conn.close()
    except Exception as exc:
        logger.warning(f"LLM cache clear failed: {exc}")
        return 0


def get_cache_stats() -> dict:
    """返回缓存统计信息（行数、总命中、估算节省 token）。"""
    try:
        _ensure_table()
        conn = _connect()
        try:
            row = conn.execute(
                f"SELECT COUNT(*) AS rows, COALESCE(SUM(hits), 0) AS total_hits, "
                f"COALESCE(SUM(est_input_tokens + est_output_tokens), 0) AS total_tokens "
                f"FROM {_CACHE_TABLE}"
            ).fetchone()
        finally:
            conn.close()
        return {
            "rows": row["rows"],
            "total_hits": row["total_hits"],
            "total_tokens_saved": row["total_tokens"],
        }
    except Exception as exc:
        logger.warning(f"LLM cache stats failed: {exc}")
        return {"rows": 0, "total_hits": 0, "total_tokens_saved": 0}
