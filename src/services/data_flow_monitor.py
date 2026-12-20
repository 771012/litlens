# -*- coding: utf-8 -*-
# 数据流监控模块：持久化记录系统内每一种数据流的事件与统计。
# 采用后台写入队列，监控写入不影响业务请求；查询直接读 SQLite。
import json
import logging
import os
import queue
import threading
from datetime import datetime, timedelta
from contextlib import contextmanager

logger = logging.getLogger(__name__)

# 系统内可监控的数据流（flow 标识）
FLOW_LABELS = {
    "auth": "认证",
    "library": "文献库",
    "extraction": "结构化抽取",
    "chat": "Agent对话",
    "comparison": "多篇对比",
    "eval": "AI评测",
    "payment": "支付",
    "feedback": "用户反馈",
    "plan_request": "升级申请",
    "admin": "管理操作",
    "llm": "LLM 调用",
    "email": "邮件发送",
    "vector": "向量库",
    "database": "数据库",
}

# 事件保留天数（超出自动清理）
EVENT_RETENTION_DAYS = int(os.getenv("DATA_FLOW_EVENT_RETENTION_DAYS", "90"))

_DDL_STATEMENTS = [
    "CREATE TABLE IF NOT EXISTS data_flow_events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user_id TEXT DEFAULT '', flow TEXT NOT NULL, action TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'success', duration_ms REAL DEFAULT 0, detail TEXT DEFAULT '', meta_json TEXT DEFAULT '')",
    "CREATE INDEX IF NOT EXISTS idx_flow_events_ts ON data_flow_events(ts)",
    "CREATE INDEX IF NOT EXISTS idx_flow_events_flow ON data_flow_events(flow, status)",
    "CREATE TABLE IF NOT EXISTS data_flow_daily_stats (flow TEXT NOT NULL, action TEXT NOT NULL, day TEXT NOT NULL, count INTEGER DEFAULT 0, error_count INTEGER DEFAULT 0, total_duration_ms REAL DEFAULT 0, PRIMARY KEY (flow, action, day))",
    "CREATE TABLE IF NOT EXISTS llm_daily_stats (day TEXT NOT NULL, flow TEXT NOT NULL, model TEXT NOT NULL, count INTEGER DEFAULT 0, error_count INTEGER DEFAULT 0, total_tokens INTEGER DEFAULT 0, total_cost REAL DEFAULT 0, total_duration_ms REAL DEFAULT 0, PRIMARY KEY (day, flow, model))",
]

# data_flow_events 表结构所需列（用于识别/重建历史残缺表）
_EVENT_TABLE_COLUMNS = (
    "id", "ts", "user_id", "flow", "action",
    "status", "duration_ms", "detail", "meta_json",
)

_checked_paths = set()
_schema_lock = threading.Lock()


@contextmanager
def _db_conn(path):
    # 监控专用的独立连接，与业务库解耦，避免写线程与业务 DB_PATH 竞争
    import sqlite3
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
    finally:
        conn.close()


def _current_db_path() -> str:
    from src.services import database as db
    return str(db.DB_PATH)


def _migrate_stale_events_table(conn) -> None:
    # 重建缺少列的历史 data_flow_events 表（幂等，按列名尽量保留旧数据）
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='data_flow_events'"
    ).fetchone()
    if not row:
        return
    columns = {r[1] for r in conn.execute("PRAGMA table_info(data_flow_events)").fetchall()}
    if set(_EVENT_TABLE_COLUMNS) <= columns:
        return
    conn.execute("DROP INDEX IF EXISTS idx_flow_events_ts")
    conn.execute("DROP INDEX IF EXISTS idx_flow_events_flow")
    conn.execute("DROP TABLE IF EXISTS data_flow_events_old")
    conn.execute("ALTER TABLE data_flow_events RENAME TO data_flow_events_old")
    conn.execute(_DDL_STATEMENTS[0])
    # 仅在旧表存在全部必填列时才保留数据（ts/flow/action 为 NOT NULL）
    required = {"ts", "flow", "action"}
    if required <= columns:
        common = [c for c in _EVENT_TABLE_COLUMNS if c in columns]
        cols = ", ".join(common)
        conn.execute(
            "INSERT INTO data_flow_events ({cols}) SELECT {cols} FROM data_flow_events_old".format(cols=cols)
        )
    conn.execute("DROP TABLE data_flow_events_old")
    conn.commit()


def _ensure_schema(path) -> None:
    # 确保监控表存在（每个数据库文件路径只初始化一次，幂等）
    path = str(path)
    if path in _checked_paths:
        return
    with _schema_lock:
        if path in _checked_paths:
            return
        with _db_conn(path) as conn:
            _migrate_stale_events_table(conn)
            conn.executescript("; ".join(_DDL_STATEMENTS))
            conn.commit()
        _checked_paths.add(path)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ---- 底层数据库操作（监控专用表） ----

def _insert_event(path, ts, user_id, flow, action, status, duration_ms, detail, meta_json) -> None:
    with _db_conn(path) as conn:
        conn.execute(
            "INSERT INTO data_flow_events (ts, user_id, flow, action, status, duration_ms, detail, meta_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, user_id or "", flow, action, status, duration_ms, detail or "", meta_json or "{}"),
        )
        conn.commit()


def _upsert_daily(path, flow, action, day, is_error, duration_ms) -> None:
    with _db_conn(path) as conn:
        conn.execute(
            "INSERT INTO data_flow_daily_stats (flow, action, day, count, error_count, total_duration_ms) VALUES (?, ?, ?, 1, ?, ?) ON CONFLICT(flow, action, day) DO UPDATE SET count = count + 1, error_count = error_count + excluded.error_count, total_duration_ms = total_duration_ms + excluded.total_duration_ms",
            (flow, action, day, 1 if is_error else 0, float(duration_ms)),
        )
        conn.commit()


def _upsert_llm_daily(path, day, flow, model, is_error, tokens, cost, duration_ms) -> None:
    with _db_conn(path) as conn:
        conn.execute(
            "INSERT INTO llm_daily_stats (day, flow, model, count, error_count, total_tokens, total_cost, total_duration_ms) VALUES (?, ?, ?, 1, ?, ?, ?, ?) ON CONFLICT(day, flow, model) DO UPDATE SET count = count + 1, error_count = error_count + excluded.error_count, total_tokens = total_tokens + excluded.total_tokens, total_cost = total_cost + excluded.total_cost, total_duration_ms = total_duration_ms + excluded.total_duration_ms",
            (day, flow, model, 1 if is_error else 0, int(tokens), float(cost), float(duration_ms)),
        )
        conn.commit()


class DataFlowMonitor:
    # 数据流监控器：事件记录 + 每日聚合，后台线程落库

    def __init__(self):
        self._queue = queue.Queue()
        self._closed = threading.Event()
        self._writer = threading.Thread(target=self._writer_loop, name="data-flow-monitor", daemon=True)
        self._writer.start()

    # ---- 写入路径 ----

    def _writer_loop(self) -> None:
        while not self._closed.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._write_item(item)
            except Exception as exc:  # noqa: BLE001
                logger.warning("数据流监控落库失败: %s", exc)
            finally:
                self._queue.task_done()

    def _write_item(self, item) -> None:
        db_path = item.get("db_path") or _current_db_path()
        _ensure_schema(db_path)
        kind = item["kind"]
        if kind == "event":
            _insert_event(
                db_path,
                ts=item["ts"], user_id=item["user_id"], flow=item["flow"],
                action=item["action"], status=item["status"],
                duration_ms=item["duration_ms"], detail=item["detail"],
                meta_json=item["meta_json"],
            )
            _upsert_daily(
                db_path,
                flow=item["flow"], action=item["action"], day=item["day"],
                is_error=(item["status"] != "success"), duration_ms=item["duration_ms"],
            )
        elif kind == "llm":
            _insert_event(
                db_path,
                ts=item["ts"], user_id="", flow="llm",
                action="call:" + item["model"], status=item["status"],
                duration_ms=item["duration_ms"],
                detail="tokens=" + str(item["tokens"]) + " cost=" + str(round(item["cost"], 4)),
                meta_json=json.dumps({
                    "model": item["model"], "tokens": item["tokens"],
                    "cost": item["cost"], "source_flow": item["source_flow"],
                }, ensure_ascii=False),
            )
            _upsert_daily(
                db_path,
                flow="llm", action="call:" + item["model"], day=item["day"],
                is_error=(item["status"] != "success"), duration_ms=item["duration_ms"],
            )
            _upsert_llm_daily(
                db_path,
                day=item["day"], flow=item["source_flow"], model=item["model"],
                is_error=(item["status"] != "success"), tokens=item["tokens"],
                cost=item["cost"], duration_ms=item["duration_ms"],
            )

    def record(self, flow: str, action: str, user_id: str = "", status: str = "success",
               duration_ms: float = 0.0, detail: str = "", meta: dict = None) -> None:
        # 记录一次数据流事件（入队异步落库，监控异常不影响业务）
        try:
            self._queue.put({
                "kind": "event",
                "ts": _now_iso(),
                "day": _today(),
                "db_path": _current_db_path(),
                "user_id": user_id or "",
                "flow": flow,
                "action": action,
                "status": status if status in ("success", "error") else "success",
                "duration_ms": round(float(duration_ms), 2),
                "detail": detail or "",
                "meta_json": json.dumps(meta or {}, ensure_ascii=False),
            })
        except Exception as exc:  # noqa: BLE001
            logger.warning("数据流事件入队失败 (%s/%s): %s", flow, action, exc)

    def record_llm(self, source_flow: str, model: str, duration_ms: float,
                   tokens: int = 0, cost: float = 0.0, is_error: bool = False) -> None:
        # 记录一次 LLM 调用：事件 + 按（业务流程 × 模型）的每日聚合
        try:
            self._queue.put({
                "kind": "llm",
                "ts": _now_iso(),
                "day": _today(),
                "db_path": _current_db_path(),
                "source_flow": source_flow or "general",
                "model": model or "unknown",
                "status": "error" if is_error else "success",
                "duration_ms": round(float(duration_ms), 2),
                "tokens": int(tokens or 0),
                "cost": round(float(cost or 0.0), 4),
            })
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 事件入队失败: %s", exc)

    def flush(self, timeout: float = 5.0) -> None:
        # 等待后台队列写完（测试/优雅关闭时调用）
        self._queue.join()

    def close(self) -> None:
        self.flush()
        self._closed.set()

    # ---- 读取路径 ----

    def get_overview(self, days: int = 1) -> list:
        # 按 flow 汇总：count / error_count / avg_duration_ms
        path = _current_db_path()
        _ensure_schema(path)
        since_day = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        with _db_conn(path) as conn:
            rows = conn.execute(
                "SELECT flow, SUM(count) AS count, SUM(error_count) AS error_count, ROUND(SUM(total_duration_ms) / CASE WHEN SUM(count) = 0 THEN 1 ELSE SUM(count) END, 2) AS avg_duration_ms FROM data_flow_daily_stats WHERE day >= ? GROUP BY flow ORDER BY count DESC",
                (since_day,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_trend(self, days: int = 14, flows: list = None) -> list:
        path = _current_db_path()
        _ensure_schema(path)
        since_day = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        with _db_conn(path) as conn:
            sql = "SELECT flow, day, SUM(count) AS count, SUM(error_count) AS error_count FROM data_flow_daily_stats WHERE day >= ?"
            params = [since_day]
            if flows:
                placeholders = ",".join("?" * len(flows))
                sql += " AND flow IN (" + placeholders + ")"
                params.extend(list(flows))
            sql += " GROUP BY flow, day ORDER BY day ASC"
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_recent_events(self, limit: int = 200, flow: str = "", status: str = "", keyword: str = "") -> list:
        path = _current_db_path()
        _ensure_schema(path)
        with _db_conn(path) as conn:
            sql = "SELECT * FROM data_flow_events WHERE 1=1"
            params = []
            if flow:
                sql += " AND flow = ?"
                params.append(flow)
            if status:
                sql += " AND status = ?"
                params.append(status)
            if keyword:
                sql += " AND (user_id LIKE ? OR detail LIKE ? OR action LIKE ? OR meta_json LIKE ?)"
                kw = "%" + keyword + "%"
                params.extend([kw, kw, kw, kw])
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(int(limit))
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_llm_breakdown(self, days: int = 7) -> list:
        path = _current_db_path()
        _ensure_schema(path)
        since_day = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        with _db_conn(path) as conn:
            rows = conn.execute(
                "SELECT flow, model, SUM(count) AS count, SUM(error_count) AS error_count, SUM(total_tokens) AS total_tokens, ROUND(SUM(total_cost), 4) AS total_cost, ROUND(SUM(total_duration_ms), 2) AS total_duration_ms FROM llm_daily_stats WHERE day >= ? GROUP BY flow, model ORDER BY count DESC",
                (since_day,),
            ).fetchall()
            return [dict(r) for r in rows]

    def prune(self, keep_days: int = EVENT_RETENTION_DAYS) -> int:
        path = _current_db_path()
        _ensure_schema(path)
        cutoff = (datetime.now() - timedelta(days=keep_days)).isoformat(timespec="seconds")
        with _db_conn(path) as conn:
            cursor = conn.execute("DELETE FROM data_flow_events WHERE ts < ?", (cutoff,))
            conn.commit()
            return cursor.rowcount


# 全局单例
data_flow_monitor = DataFlowMonitor()
