# -*- coding: utf-8 -*-
"""SQLite 数据库操作"""
import sqlite3
import json
import logging
import time
import uuid
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from contextlib import contextmanager

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.config import (
    DB_PATH,
    COMPARISON_RESULT_CACHE_TTL_SECONDS,
    SINGLE_USER_ID,
    SINGLE_USER_MODE,
    SINGLE_USER_NAME,
)
from src.services.performance_monitor import monitor
from src.services.data_flow_monitor import data_flow_monitor

logger = logging.getLogger(__name__)


@contextmanager
def get_connection() -> sqlite3.Connection:
    """获取数据库连接（启用 WAL 与外键）"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    _db_start = time.monotonic()
    try:
        yield conn
    except Exception:
        monitor.record_db_operation(time.monotonic() - _db_start, is_error=True)
        data_flow_monitor.record(
            "database", "operation", status="error",
            duration_ms=(time.monotonic() - _db_start) * 1000,
        )
        raise
    else:
        monitor.record_db_operation(time.monotonic() - _db_start, is_error=False)
    finally:
        conn.close()


def _migrate_add_user_id(conn):
    """为旧数据表补充 user_id 列（幂等迁移）"""
    migrations = [
        ("papers", "user_id TEXT DEFAULT ''"),
        ("chat_sessions", "user_id TEXT DEFAULT ''"),
        ("comparison_history", "user_id TEXT DEFAULT ''"),
    ]
    for table, col_def in migrations:
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not table_exists:
            continue
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        col_name = col_def.split()[0]
        if col_name not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
            print(f"[DB Migration] Added {col_name} to {table}")

def _migrate_add_edited_columns(conn):
    """为 comparison_history 增加用户编辑列"""
    migrations = [
        ("comparison_history", "edited_result TEXT DEFAULT ''"),
        ("comparison_history", "edited_at TEXT DEFAULT ''"),
    ]
    for table, col_def in migrations:
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        col_name = col_def.split()[0]
        if col_name not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
            print(f"[DB Migration] Added {col_name} to {table}")


def _migrate_add_profile_signature(conn):
    """为 paper_profiles 增加签名列（旧档案无签名，读取时视为失效）"""
    table_exists = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", ("paper_profiles",)
    ).fetchone()
    if not table_exists:
        return
    columns = [row[1] for row in conn.execute("PRAGMA table_info(paper_profiles)").fetchall()]
    if "signature" not in columns:
        conn.execute("ALTER TABLE paper_profiles ADD COLUMN signature TEXT DEFAULT ''")
        print("[DB Migration] Added signature to paper_profiles")



def init_db():
    """初始化数据库：创建表结构并执行迁移"""
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                display_name TEXT DEFAULT '',
                avatar TEXT DEFAULT '',
                plan TEXT DEFAULT 'free',
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
           );

            CREATE TABLE IF NOT EXISTS user_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                count INTEGER DEFAULT 0,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(user_id, action, period_start)
            );

            CREATE TABLE IF NOT EXISTS papers (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                filepath TEXT NOT NULL,
                authors TEXT,
                year TEXT,
                task_direction TEXT,
                upload_time TEXT NOT NULL,
                category TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS extractions (
                id TEXT PRIMARY KEY,
                paper_id TEXT NOT NULL,
                extracted_data TEXT NOT NULL,
                extract_time TEXT NOT NULL,
                FOREIGN KEY (paper_id) REFERENCES papers(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS extraction_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                is_default INTEGER DEFAULT 0,
                is_system INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS extraction_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                template_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (template_id) REFERENCES extraction_templates(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS extraction_fields (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (category_id) REFERENCES extraction_categories(id) ON DELETE CASCADE
            );


            CREATE TABLE IF NOT EXISTS chat_sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT DEFAULT '',
                is_favorite INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS comparison_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                paper_ids TEXT NOT NULL,
                comparison_result TEXT NOT NULL,
                compare_time TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS comparison_result_cache (
                cache_key TEXT PRIMARY KEY,
                paper_ids TEXT NOT NULL,
                lang TEXT NOT NULL,
                report TEXT NOT NULL,
                citations TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS paper_profiles (
                paper_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                digest TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS paper_retrieval_cache (
                paper_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                signature TEXT NOT NULL,
                chunks TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (paper_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS paper_comparison_columns (
                paper_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                signature TEXT NOT NULL,
                lang TEXT NOT NULL,
                cells TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (paper_id, lang)
            );

            CREATE TABLE IF NOT EXISTS eval_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT NOT NULL,
                eval_type TEXT NOT NULL,
                result_json TEXT NOT NULL,
                overall_score REAL DEFAULT 0,
                trustworthiness_level TEXT DEFAULT '',
                evaluated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS extraction_edits (
                paper_id TEXT PRIMARY KEY,
                edited_data TEXT NOT NULL,
                edited_at TEXT NOT NULL,
                FOREIGN KEY (paper_id) REFERENCES papers(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS plan_requests (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                requested_plan TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                handled_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                out_trade_no TEXT UNIQUE NOT NULL,
                description TEXT NOT NULL,
                amount_fen INTEGER NOT NULL,
                plan TEXT NOT NULL,
                channel TEXT DEFAULT 'wechat',
                status TEXT DEFAULT 'PENDING',
                code_url TEXT DEFAULT '',
                transaction_id TEXT DEFAULT '',
                time_expire TEXT DEFAULT '',
                notify_raw TEXT DEFAULT '',
                paid_at TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS refunds (
                id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                out_refund_no TEXT UNIQUE NOT NULL,
                refund_fen INTEGER NOT NULL,
                reason TEXT DEFAULT '',
                status TEXT DEFAULT 'PROCESSING',
                refund_id TEXT DEFAULT '',
                refund_raw TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS content_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                module TEXT NOT NULL,
                target_id TEXT NOT NULL,
                reaction TEXT NOT NULL,
                feedback_text TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(user_id, module, target_id)
            );

        """)
        conn.commit()

        # 兼容旧数据：迁移补充 user_id 列
        _migrate_add_user_id(conn)
        _migrate_add_edited_columns(conn)
        _migrate_add_profile_signature(conn)

        _migrate_add_channel_column(conn)
        _migrate_add_plan_columns(conn)
        _migrate_add_template_domain(conn)
        # Add is_admin column
        cols = [row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "is_admin" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
        conn.commit()


# === 用户 CRUD ===
def create_user(user_id: str, username: str, email: str, password_hash: str,
                display_name: str = "") -> dict:
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO users
               (id, username, email, password_hash, display_name, avatar,
                plan, is_active, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, '', 'free', 1, ?, ?)""",
            (user_id, username, email, password_hash, display_name, now, now)
        )
        conn.commit()
    return get_user_by_id(user_id)


def ensure_local_user() -> Optional[dict]:
    """确保单机模式的固定本地用户存在（幂等）。

    单机版不做登录，但仍沿用 user_id 维度的表结构，因此需要一个固定的用户行
    来承载论文 / 会话数据：首次启动创建，之后直接复用。这样单机版与 SaaS 版
    共用一套 schema，不需要数据迁移。
    """
    existing = get_user_by_id(SINGLE_USER_ID)
    if existing:
        return existing
    try:
        create_user(
            user_id=SINGLE_USER_ID,
            username=SINGLE_USER_NAME,
            email=f"{SINGLE_USER_NAME}@localhost",
            # 占位值：单机模式不走密码登录，此哈希不可用于认证
            password_hash="!single-user-mode",
            display_name=SINGLE_USER_NAME,
        )
    except Exception as exc:  # noqa: BLE001 - 并发启动时可能已被另一进程创建
        logger.warning("创建本地用户失败（可能已存在）: %s", exc)
    # 单机 = 自己的机器：给最高套餐，避免任何额度拦截
    try:
        with get_connection() as conn:
            conn.execute(
                "UPDATE users SET plan = 'pro', is_admin = 1 WHERE id = ?",
                (SINGLE_USER_ID,),
            )
            conn.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("本地用户套餐提升失败: %s", exc)
    return get_user_by_id(SINGLE_USER_ID)


def get_user_by_id(user_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row:
            user = dict(row)
            user.pop("password_hash", None)
            return user
        return None


def get_user_by_username(username: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        return dict(row) if row else None


def get_user_by_email(email: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
        return dict(row) if row else None


def update_user_profile(user_id: str, display_name: str = None, avatar: str = None) -> None:
    with get_connection() as conn:
        updates = []
        params = []
        if display_name is not None:
            updates.append("display_name = ?")
            params.append(display_name)
        if avatar is not None:
            updates.append("avatar = ?")
            params.append(avatar)
        if updates:
            updates.append("updated_at = ?")
            params.append(datetime.now().isoformat())
            params.append(user_id)
            conn.execute(
                f"UPDATE users SET {', '.join(updates)} WHERE id = ?",
                params
            )
            conn.commit()


def update_user_password(user_id: str, password_hash: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (password_hash, datetime.now().isoformat(), user_id)
        )
        conn.commit()


def get_user_usage_summary(user_id: str) -> dict:
    plan = get_effective_plan(user_id)
    today = datetime.now().strftime("%Y-%m-%d")
    with get_connection() as conn:
        is_admin_row = conn.execute(
            "SELECT is_admin FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        admin = is_admin_row and is_admin_row["is_admin"]
        paper_count = conn.execute(
            "SELECT COUNT(*) FROM papers WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        rows = conn.execute(
            """SELECT action, count FROM user_usage
               WHERE user_id = ? AND period_start = ?""",
            (user_id, today)
        ).fetchall()
        usage_map = {r["action"]: r["count"] for r in rows}
        session_count = conn.execute("SELECT COUNT(*) FROM chat_sessions WHERE user_id = ?", (user_id,)).fetchone()[0]
    usage = {}
    usage["papers"] = {"used": paper_count, "limit": 999999 if admin else QUOTA_LIMITS["papers"].get(plan, 10)}
    usage["chat_sessions"] = {
        "used": session_count,
        "limit": 999999 if admin else QUOTA_LIMITS["chat_sessions"].get(plan, 10),
    }
    usage["papers_per_comparison"] = {
        "used": 0,
        "limit": 999999 if admin else QUOTA_LIMITS["papers_per_comparison"].get(plan, 3),
    }
    usage["papers_per_chat"] = {
        "used": 0,
        "limit": 999999 if admin else QUOTA_LIMITS["papers_per_chat"].get(plan, 3),
    }
    usage["max_file_size_mb"] = {
        "used": 0,
        "limit": 999999 if admin else QUOTA_LIMITS["max_file_size_mb"].get(plan, 10),
    }
    usage["max_pages_per_paper"] = {
        "used": 0,
        "limit": 999999 if admin else QUOTA_LIMITS["max_pages_per_paper"].get(plan, 60),
    }
    for action in ("extractions_per_day", "comparisons_per_day", "chat_messages_per_day"):
        usage[action] = {
            "used": usage_map.get(action, 0),
            "limit": 999999 if admin else QUOTA_LIMITS[action].get(plan, 10),
        }
        # Include template-related limits (not usage counts, just limits)
    limits = {
        "custom_templates": 0 if admin else QUOTA_LIMITS["custom_templates"].get(plan, 0),
        "max_categories_per_template": 999999 if admin else QUOTA_LIMITS["max_categories_per_template"].get(plan, 5),
        "max_fields_per_category": 999999 if admin else QUOTA_LIMITS["max_fields_per_category"].get(plan, 5),
    }
    all_limits = {}
    for _plan in ("free", "pro", "enterprise"):
        all_limits[_plan] = {
            _action: _plan_limits.get(_plan, 0)
            for _action, _plan_limits in QUOTA_LIMITS.items()
        }
    return {"usage": usage, "plan": plan, "limits": limits, "all_limits": all_limits}


# === 额度配置 ===

QUOTA_LIMITS = {
    "papers": {"free": 5, "pro": 30, "enterprise": 999},
    "uploads_per_day": {"free": 5, "pro": 50, "enterprise": 999},
    "extractions_per_day": {"free": 5, "pro": 30, "enterprise": 999},
    "comparisons_per_day": {"free": 3, "pro": 10, "enterprise": 999},
    "chat_messages_per_day": {"free": 5, "pro": 30, "enterprise": 999},
    "papers_per_comparison": {"free": 3, "pro": 10, "enterprise": 30},
    "papers_per_chat": {"free": 3, "pro": 10, "enterprise": 30},
    "chat_sessions": {"free": 3, "pro": 30, "enterprise": 100},
    "max_file_size_mb": {"free": 10, "pro": 30, "enterprise": 100},
    "max_pages_per_paper": {"free": 60, "pro": 200, "enterprise": 1000},

    "custom_templates": {"free": 0, "pro": 3, "enterprise": 10},
    "max_categories_per_template": {"free": 5, "pro": 8, "enterprise": 15},
    "max_fields_per_category": {"free": 5, "pro": 8, "enterprise": 15},}


def _get_user_plan(user_id: str) -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT plan FROM users WHERE id = ?", (user_id,)).fetchone()
        return row["plan"] if row else "free"


def get_effective_plan(user_id: str) -> str:
    """返回用户有效套餐：pro 且已过期按 free 计算；plan_expires_at 空 = 永久"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT plan, plan_expires_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if not row:
            return "free"
    plan = row["plan"]
    if plan == "free" or not row["plan_expires_at"]:
        return plan
    try:
        tz = timezone(timedelta(hours=8))
        expires = datetime.fromisoformat(row["plan_expires_at"])
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=tz)
        if expires < datetime.now(tz):
            return "free"
    except ValueError:
        return plan
    return plan


def get_quota_limit(user_id: str, action: str) -> int:
    """Get the quota limit for a specific action for a user."""
    with get_connection() as conn:
        admin_row = conn.execute(
            "SELECT is_admin FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if admin_row and admin_row["is_admin"]:
            return 999999
    plan = get_effective_plan(user_id)
    return QUOTA_LIMITS.get(action, {}).get(plan, 10)


_PLAN_ORDER = ("free", "pro", "enterprise")


def get_upgrade_limit(user_id: str, action: str):
    """返回比当前套餐高一档的额度上限，用于升级引导文案；已是最高档返回 None"""
    plan = get_effective_plan(user_id)
    plan_limits = QUOTA_LIMITS.get(action, {})
    if plan not in _PLAN_ORDER:
        return None
    for next_plan in _PLAN_ORDER[_PLAN_ORDER.index(plan) + 1:]:
        if next_plan in plan_limits:
            return plan_limits[next_plan]
    return None


def _library_paper_count(user_id: str) -> int:
    """论文库实际条数：论文数量配额以它为口径，与用量看板/升级弹窗一致"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM papers WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row[0] if row else 0


def check_quota(user_id: str, action: str) -> tuple:
    """check quota (allowed, current, limit)
    Admin accounts are not quota-limited.
    """
    # 单机模式没有套餐概念：任何配额一律视为不限
    if SINGLE_USER_MODE:
        return (True, 0, 999999)
    today = datetime.now().strftime("%Y-%m-%d")
    with get_connection() as conn:
        admin_row = conn.execute(
            "SELECT is_admin FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if admin_row and admin_row["is_admin"]:
            row = conn.execute(
                """SELECT count FROM user_usage
                   WHERE user_id = ? AND action = ? AND period_start = ?""",
                (user_id, action, today)
            ).fetchone()
            current = row["count"] if row else 0
            return (True, current, 999999)
    plan = get_effective_plan(user_id)
    limit = QUOTA_LIMITS.get(action, {}).get(plan, 10)
    if action == "papers":
        # 论文数量是库容量：按库内实际条数判定，不再按当日写入计数
        current = _library_paper_count(user_id)
        return (current < limit, current, limit)
    with get_connection() as conn:
        row = conn.execute(
            """SELECT count FROM user_usage
               WHERE user_id = ? AND action = ? AND period_start = ?""",
            (user_id, action, today)
        ).fetchone()
        current = row["count"] if row else 0
    return (current < limit, current, limit)


def increment_usage(user_id: str, action: str) -> None:
    """增加用量计数"""
    today = datetime.now().strftime("%Y-%m-%d")
    tomorrow = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    from datetime import timedelta
    period_end = (tomorrow + timedelta(days=1)).strftime("%Y-%m-%d")
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO user_usage (user_id, action, count, period_start, period_end)
               VALUES (?, ?, 1, ?, ?)
               ON CONFLICT(user_id, action, period_start)
               DO UPDATE SET count = count + 1""",
            (user_id, action, today, period_end)
        )
        conn.commit()


# === 论文 CRUD ===

def add_paper(paper_id: str, user_id: str, title: str, filename: str, filepath: str,
              authors: str = "", year: str = "", task_direction: str = "",
              file_size: int = 0) -> None:
    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO papers
               (id, user_id, title, filename, filepath, authors, year, task_direction,
                upload_time, category, file_size)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (paper_id, user_id, title, filename, filepath, authors, year,
             task_direction, datetime.now().isoformat(), "", file_size)
        )
        conn.commit()


def get_all_papers(user_id: str = "") -> list[dict]:
    with get_connection() as conn:
        if user_id:
            rows = conn.execute(
                "SELECT * FROM papers WHERE user_id = ? ORDER BY upload_time DESC",
                (user_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM papers ORDER BY upload_time DESC"
            ).fetchall()
        return [dict(row) for row in rows]


def get_paper_by_id(paper_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM papers WHERE id = ?", (paper_id,)
        ).fetchone()
        return dict(row) if row else None


def delete_paper(paper_id: str) -> bool:
    with get_connection() as conn:
        conn.execute("DELETE FROM paper_profiles WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM paper_retrieval_cache WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM paper_comparison_columns WHERE paper_id = ?", (paper_id,))
        cursor = conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
        conn.commit()
        return cursor.rowcount > 0


def update_paper_category(paper_id: str, category: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE papers SET category = ? WHERE id = ?", (category, paper_id)
        )
        conn.commit()


def update_paper(paper_id: str, fields: dict) -> bool:
    """更新论文属性（title/authors/year/task_direction/category）

    Args:
        paper_id: 论文ID
        fields: 需要更新的字段字典（仅白名单字段生效）
    Returns:
        是否成功更新了至少一个字段
    """
    allowed = {"title", "authors", "year", "task_direction", "category"}
    updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not updates:
        return False
    assignments = ", ".join(f"{k} = ?" for k in updates)
    params = list(updates.values()) + [paper_id]
    with get_connection() as conn:
        cursor = conn.execute(
            f"UPDATE papers SET {assignments} WHERE id = ?", params
        )
        conn.commit()
        return cursor.rowcount > 0


# === 结构化抽取 ===

def save_extraction(paper_id: str, extraction_id: str, data: dict) -> None:
    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO extractions
               (id, paper_id, extracted_data, extract_time)
               VALUES (?, ?, ?, ?)""",
            (extraction_id, paper_id, json.dumps(data, ensure_ascii=False),
             datetime.now().isoformat())
        )
        conn.commit()


def get_extraction(paper_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            """SELECT extracted_data FROM extractions
               WHERE paper_id = ? ORDER BY extract_time DESC LIMIT 1""",
            (paper_id,)
        ).fetchone()
        if row:
            return json.loads(row["extracted_data"])
        return None


def get_extracted_paper_ids(paper_ids: list) -> set:
    """批量查询已有抽取结果的论文 ID（列表接口使用，避免逐篇查询）"""
    ids = [pid for pid in (paper_ids or []) if pid]
    if not ids:
        return set()
    placeholders = ",".join("?" for _ in ids)
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT DISTINCT paper_id FROM extractions WHERE paper_id IN ({placeholders})",
            ids,
        ).fetchall()
        return {row["paper_id"] for row in rows}


def save_extraction_edit(paper_id: str, data: dict) -> None:
    """保存用户编辑的抽取结构（覆盖层）"""
    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO extraction_edits
               (paper_id, edited_data, edited_at)
               VALUES (?, ?, ?)""",
            (paper_id, json.dumps(data, ensure_ascii=False), datetime.now().isoformat()),
        )
        conn.commit()


def get_extraction_edit(paper_id: str) -> Optional[dict]:
    """读取用户编辑的抽取结构"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT edited_data FROM extraction_edits WHERE paper_id = ?", (paper_id,)
        ).fetchone()
        return json.loads(row["edited_data"]) if row else None


def clear_extraction_edit(paper_id: str) -> None:
    """清除用户编辑，还原为 LLM 原始结果"""
    with get_connection() as conn:
        conn.execute("DELETE FROM extraction_edits WHERE paper_id = ?", (paper_id,))
        conn.commit()



# === 升级申请 ===

def create_plan_request(user_id: str, plan: str) -> dict:
    """创建升级申请；已有 pending 申请时返回现有申请"""
    with get_connection() as conn:
        existing = conn.execute(
            """SELECT * FROM plan_requests
               WHERE user_id = ? AND status = 'pending'
               ORDER BY created_at DESC LIMIT 1""",
            (user_id,),
        ).fetchone()
        if existing:
            return dict(existing)
        request_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        conn.execute(
            """INSERT INTO plan_requests (id, user_id, requested_plan, status, created_at, handled_at)
               VALUES (?, ?, ?, 'pending', ?, NULL)""",
            (request_id, user_id, plan, now),
        )
        conn.commit()
        return get_latest_plan_request(user_id)


def get_latest_plan_request(user_id: str) -> dict:
    """获取用户最新一条升级申请"""
    with get_connection() as conn:
        row = conn.execute(
            """SELECT * FROM plan_requests WHERE user_id = ?
               ORDER BY created_at DESC LIMIT 1""",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def list_plan_requests(status: str = "") -> list[dict]:
    """按状态列出升级申请（含申请人信息）"""
    with get_connection() as conn:
        if status:
            rows = conn.execute(
                """SELECT r.*, u.username, u.email FROM plan_requests r
                   LEFT JOIN users u ON u.id = r.user_id
                   WHERE r.status = ?
                   ORDER BY r.created_at DESC""",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT r.*, u.username, u.email FROM plan_requests r
                   LEFT JOIN users u ON u.id = r.user_id
                   ORDER BY r.created_at DESC"""
            ).fetchall()
        return [dict(r) for r in rows]


def handle_plan_request(request_id: str, status: str) -> dict:
    """处理升级申请；status=approved 时改用户套餐，返回最新申请（不存在返回 None）"""
    if status not in ("approved", "rejected"):
        raise ValueError("status must be approved or rejected")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM plan_requests WHERE id = ?", (request_id,)
        ).fetchone()
        if not row:
            return None
        if row["status"] != "pending":
            return dict(row)
        conn.execute(
            "UPDATE plan_requests SET status = ?, handled_at = ? WHERE id = ?",
            (status, datetime.now().isoformat(), request_id),
        )
        if status == "approved":
            conn.execute(
                "UPDATE users SET plan = ? WHERE id = ?",
                (row["requested_plan"], row["user_id"]),
            )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM plan_requests WHERE id = ?", (request_id,)
        ).fetchone()
        return dict(updated)


# === 会话管理 ===

def prune_chat_sessions(user_id: str, limit: int) -> int:
    """当会话数超过上限时，删除最早的未收藏会话，返回删除数量"""
    with get_connection() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM chat_sessions WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        if total <= limit:
            return 0
        rows = conn.execute(
            """SELECT id FROM chat_sessions
               WHERE user_id = ? AND is_favorite = 0
               ORDER BY created_at ASC, id ASC""",
            (user_id,),
        ).fetchall()
        to_delete = rows[: total - limit]
        deleted = 0
        for row in to_delete:
            conn.execute("DELETE FROM chat_sessions WHERE id = ?", (row["id"],))
            deleted += 1
        conn.commit()
        return deleted


def create_chat_session(session_id: str, user_id: str, title: str = "") -> None:
    """创建新的聊天会话"""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO chat_sessions
               (id, user_id, title, is_favorite, created_at, updated_at)
               VALUES (?, ?, ?, 0, ?, ?)""",
            (session_id, user_id, title, now, now)
        )
        conn.commit()

    # 超过会话数量上限时，自动删除最早的未收藏会话
    prune_chat_sessions(user_id, get_quota_limit(user_id, "chat_sessions"))

def get_chat_sessions(user_id: str = "") -> list[dict]:
    """获取聊天会话列表"""
    with get_connection() as conn:
        if user_id:
            rows = conn.execute(
                """SELECT s.id, s.title, s.is_favorite, s.created_at, s.updated_at,
                          COUNT(h.id) as message_count
                   FROM chat_sessions s
                   LEFT JOIN chat_history h ON h.session_id = s.id
                   WHERE s.user_id = ?
                   GROUP BY s.id
                   ORDER BY s.is_favorite DESC, s.updated_at DESC""",
                (user_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT s.id, s.title, s.is_favorite, s.created_at, s.updated_at,
                          COUNT(h.id) as message_count
                   FROM chat_sessions s
                   LEFT JOIN chat_history h ON h.session_id = s.id
                   GROUP BY s.id
                   ORDER BY s.is_favorite DESC, s.updated_at DESC"""
            ).fetchall()
        result = []
        for row in rows:
            result.append({
                "id": row["id"],
                "title": row["title"] or row["id"][:8] + "...",
                "is_favorite": bool(row["is_favorite"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "message_count": row["message_count"],
            })
        return result


def delete_chat_session(session_id: str) -> bool:
    """删除聊天会话"""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
        conn.commit()
        return cursor.rowcount > 0


def toggle_session_favorite(session_id: str) -> bool:
    """切换会话收藏状态"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT is_favorite FROM chat_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            return False
        new_val = 0 if row["is_favorite"] else 1
        conn.execute(
            "UPDATE chat_sessions SET is_favorite = ? WHERE id = ?", (new_val, session_id)
        )
        conn.commit()
        return bool(new_val)


def rename_session(session_id: str, title: str) -> bool:
    """重命名会话"""
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
            (title, datetime.now().isoformat(), session_id)
        )
        conn.commit()
        return cursor.rowcount > 0


def update_session_title(session_id: str) -> None:
    """更新会话时间戳"""
    with get_connection() as conn:
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(), session_id)
        )
        conn.commit()


def update_session_title_from_message(session_id: str, content: str) -> None:
    """当会话标题为空时，用消息内容更新标题"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT title, is_favorite FROM chat_sessions WHERE id = ?", (session_id,)
        ).fetchone()

        now = datetime.now().isoformat()

        if not row:
            title = content[:50] if content else session_id[:8]
            conn.execute(
                """INSERT INTO chat_sessions (id, user_id, title, is_favorite, created_at, updated_at)
                   VALUES (?, '', ?, 0, ?, ?)""",
                (session_id, title, now, now)
            )
        elif not row["title"]:
            title = content[:50] if content else session_id[:8]
            conn.execute(
                "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, session_id)
            )
        else:
            conn.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
                (now, session_id)
            )

        conn.commit()


# === 消息记录 ===

def save_chat_message(session_id: str, role: str, content: str) -> Optional[int]:
    with get_connection() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO chat_sessions
               (id, user_id, title, is_favorite, created_at, updated_at)
               VALUES (?, '', '', 0, ?, ?)""",
            (session_id, datetime.now().isoformat(), datetime.now().isoformat())
        )
        cursor = conn.execute(
            """INSERT INTO chat_history (session_id, role, content, timestamp)
               VALUES (?, ?, ?, ?)""",
            (session_id, role, content, datetime.now().isoformat())
        )
        conn.commit()
    message_id = cursor.lastrowid
    if role == "user":
        update_session_title_from_message(session_id, content)
    else:
        update_session_title(session_id)
    return message_id


def prune_chat_history(session_id: str, max_messages: int) -> int:
    """单个会话消息数超过上限时删除最早对话，保持 user/assistant 成对，返回删除条数"""
    if max_messages <= 0:
        return 0
    with get_connection() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM chat_history WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
        excess = total - max_messages
        if excess <= 0:
            return 0
        if excess % 2:
            excess += 1
        rows = conn.execute(
            """SELECT id FROM chat_history
               WHERE session_id = ?
               ORDER BY timestamp ASC, id ASC
               LIMIT ?""",
            (session_id, excess),
        ).fetchall()
        ids = [row["id"] for row in rows]
        if ids:
            placeholders = ",".join("?" * len(ids))
            conn.execute(
                f"DELETE FROM chat_history WHERE id IN ({placeholders})", ids
            )
            conn.commit()
        return len(ids)


def get_chat_history(session_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT id, role, content FROM chat_history
               WHERE session_id = ? ORDER BY timestamp ASC""",
            (session_id,)
        ).fetchall()
        return [dict(row) for row in rows]


def get_chat_session_user_id(session_id: str) -> Optional[str]:
    """返回会话所属用户 ID；会话不存在时返回 None"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT user_id FROM chat_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return row["user_id"] if row else None


# === 内容反馈（点赞/踩） ===

_CONTENT_FEEDBACK_MODULES = ("comparison", "chat", "extraction")
_CONTENT_FEEDBACK_REACTIONS = ("up", "down")


def save_content_feedback(user_id: str, module: str, target_id: str,
                          reaction: str, feedback_text: str = "") -> Optional[dict]:
    """写入/更新用户对生成内容的点赞踩反馈；每个用户/模块/目标唯一，重复提交即更新。"""
    if module not in _CONTENT_FEEDBACK_MODULES:
        return None
    if reaction not in _CONTENT_FEEDBACK_REACTIONS:
        return None
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO content_feedback
               (user_id, module, target_id, reaction, feedback_text, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id, module, target_id) DO UPDATE SET
                   reaction = excluded.reaction,
                   feedback_text = excluded.feedback_text,
                   updated_at = excluded.updated_at""",
            (user_id, module, target_id, reaction, feedback_text, now, now),
        )
        conn.commit()
    return get_content_feedback(user_id, module, target_id)


def get_content_feedback(user_id: str, module: str, target_id: str) -> Optional[dict]:
    """查询用户对某条生成内容的反馈状态；未反馈返回 None。"""
    with get_connection() as conn:
        row = conn.execute(
            """SELECT id, user_id, module, target_id, reaction,
                      feedback_text, created_at, updated_at
               FROM content_feedback
               WHERE user_id = ? AND module = ? AND target_id = ?""",
            (user_id, module, target_id),
        ).fetchone()
        return dict(row) if row else None


def list_content_feedback(module: str = "", reaction: str = "", keyword: str = "",
                          limit: int = 200, offset: int = 0) -> list[dict]:
    """后台收集列表：可过滤模块/态度/关键词（用户名或反馈文本），关联用户信息。"""
    limit = max(1, min(int(limit), 1000))
    offset = max(0, int(offset))
    clauses = []
    params = []
    if module:
        clauses.append("cf.module = ?")
        params.append(module)
    if reaction:
        clauses.append("cf.reaction = ?")
        params.append(reaction)
    if keyword:
        clauses.append("(u.username LIKE ? OR cf.feedback_text LIKE ? OR cf.target_id LIKE ?)")
        kw = f"%{keyword}%"
        params.extend([kw, kw, kw])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.extend([limit, offset])
    with get_connection() as conn:
        rows = conn.execute(
            f"""SELECT cf.id, cf.user_id, u.username, u.email, cf.module,
                       cf.target_id, cf.reaction, cf.feedback_text,
                       cf.created_at, cf.updated_at
                FROM content_feedback cf
                LEFT JOIN users u ON u.id = cf.user_id
                {where}
                ORDER BY cf.created_at DESC, cf.id DESC
                LIMIT ? OFFSET ?""",
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_content_feedback_stats() -> dict:
    """后台统计：按模块聚合总数与 up/down 数量。"""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT module, reaction, COUNT(*) AS cnt
               FROM content_feedback
               GROUP BY module, reaction""",
        ).fetchall()
    by_module: dict = {}
    total_up = 0
    total_down = 0
    for row in rows:
        item = by_module.setdefault(row["module"], {"total": 0, "up": 0, "down": 0})
        item["total"] += row["cnt"]
        if row["reaction"] == "up":
            item["up"] = row["cnt"]
            total_up += row["cnt"]
        elif row["reaction"] == "down":
            item["down"] = row["cnt"]
            total_down += row["cnt"]
    return {
        "total": sum(item["total"] for item in by_module.values()),
        "up": total_up,
        "down": total_down,
        "by_module": by_module,
    }


def delete_content_feedback(user_id: str, module: str, target_id: str) -> bool:
    """删除用户对某条生成内容的点赞/踩反馈。"""
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM content_feedback WHERE user_id = ? AND module = ? AND target_id = ?",
            (user_id, module, target_id),
        )
        conn.commit()
        return cursor.rowcount > 0


# === 对比记录 ===

def save_comparison(user_id: str, paper_ids: list[str], result: dict) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO comparison_history
               (user_id, paper_ids, comparison_result, compare_time)
               VALUES (?, ?, ?, ?)""",
            (user_id, json.dumps(paper_ids), json.dumps(result, ensure_ascii=False),
             datetime.now().isoformat())
        )
        conn.commit()
        return cursor.lastrowid


# === Admin Functions ===

def get_system_stats() -> dict:
    with get_connection() as conn:
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        active_users = conn.execute("SELECT COUNT(*) FROM users WHERE is_active = 1").fetchone()[0]
        admin_count = conn.execute("SELECT COUNT(*) FROM users WHERE is_admin = 1").fetchone()[0]
        paper_count = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        extraction_count = conn.execute("SELECT COUNT(*) FROM extractions").fetchone()[0]
        chat_session_count = conn.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0]
        comparison_count = conn.execute("SELECT COUNT(*) FROM comparison_history").fetchone()[0]
        total_file_size = conn.execute("SELECT COALESCE(SUM(file_size), 0) FROM papers").fetchone()[0]

        plan_stats = {}
        for row in conn.execute("SELECT plan, COUNT(*) as cnt FROM users GROUP BY plan").fetchall():
            plan_stats[row[0]] = row[1]

        from datetime import datetime, timedelta
        seven_days_ago = (datetime.now() - timedelta(days=7)).isoformat()
        recent_users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE created_at >= ?", (seven_days_ago,)
        ).fetchone()[0]
        recent_papers = conn.execute(
            "SELECT COUNT(*) FROM papers WHERE upload_time >= ?", (seven_days_ago,)
        ).fetchone()[0]

    return {
        "users": {"total": user_count, "active": active_users, "admin": admin_count, "recent_7d": recent_users},
        "papers": {"total": paper_count, "total_size_mb": round(total_file_size / 1048576, 2), "recent_7d": recent_papers},
        "extractions": {"total": extraction_count},
        "chat_sessions": {"total": chat_session_count},
        "comparisons": {"total": comparison_count},
        "plan_distribution": plan_stats,
    }


def admin_get_all_users(keyword: str = "") -> list:
    with get_connection() as conn:
        if keyword:
            kw = f"%{keyword}%"
            rows = conn.execute(
                "SELECT * FROM users WHERE username LIKE ? OR email LIKE ? OR display_name LIKE ? ORDER BY created_at DESC",
                (kw, kw, kw)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
        users = []
        for row in rows:
            user = dict(row)
            user.pop("password_hash", None)
            paper_count = conn.execute("SELECT COUNT(*) FROM papers WHERE user_id = ?", (user["id"],)).fetchone()[0]
            user["paper_count"] = paper_count
            users.append(user)
        return users


def admin_update_user(user_id: str, **kwargs) -> dict:
    allowed = {"plan", "is_active", "is_admin", "display_name"}
    updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if not updates:
        return get_user_by_id(user_id)

    sets = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values())

    from datetime import datetime
    sets += ", updated_at = ?"
    values.append(datetime.now().isoformat())
    values.append(user_id)

    with get_connection() as conn:
        conn.execute(f"UPDATE users SET {sets} WHERE id = ?", values)
        conn.commit()
    return get_user_by_id(user_id)


def _delete_user_all(conn, user_id: str) -> None:
    """删除用户全部关联数据（物理文件 + 数据库记录），供管理员删除与自助注销复用。"""
    paper_rows = conn.execute("SELECT filepath FROM papers WHERE user_id = ?", (user_id,)).fetchall()
    for row in paper_rows:
        try:
            import os
            if row[0] and os.path.exists(row[0]):
                os.remove(row[0])
        except Exception:
            pass
    conn.execute("DELETE FROM chat_history WHERE session_id IN (SELECT id FROM chat_sessions WHERE user_id = ?)", (user_id,))
    conn.execute("DELETE FROM chat_sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM extractions WHERE paper_id IN (SELECT id FROM papers WHERE user_id = ?)", (user_id,))
    conn.execute("DELETE FROM extraction_edits WHERE paper_id IN (SELECT id FROM papers WHERE user_id = ?)", (user_id,))
    conn.execute("DELETE FROM comparison_history WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_usage WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM eval_results WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM extraction_templates WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM plan_requests WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM refunds WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM orders WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM paper_profiles WHERE paper_id IN (SELECT id FROM papers WHERE user_id = ?)", (user_id,))
    conn.execute("DELETE FROM papers WHERE user_id = ?", (user_id,))


def admin_delete_user(user_id: str) -> bool:
    """管理员删除用户及其全部数据（硬删除）。"""
    with get_connection() as conn:
        _delete_user_all(conn, user_id)
        cursor = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return cursor.rowcount > 0


def delete_user_account(user_id: str) -> bool:
    """自助注销账号（硬删除用户及其全部数据）。"""
    with get_connection() as conn:
        _delete_user_all(conn, user_id)
        cursor = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return cursor.rowcount > 0


def count_admins() -> int:
    """统计系统管理员数量。"""
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1").fetchone()
        return row["c"] if row else 0


def admin_get_all_papers(keyword: str = "") -> list:
    with get_connection() as conn:
        if keyword:
            kw = f"%{keyword}%"
            rows = conn.execute(
                "SELECT p.*, u.username, u.email FROM papers p LEFT JOIN users u ON p.user_id = u.id WHERE p.title LIKE ? OR p.authors LIKE ? OR u.username LIKE ? ORDER BY p.upload_time DESC",
                (kw, kw, kw)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT p.*, u.username, u.email FROM papers p LEFT JOIN users u ON p.user_id = u.id ORDER BY p.upload_time DESC"
            ).fetchall()
        return [dict(row) for row in rows]


def admin_list_refunds(status: str = "", keyword: str = "", limit: int = 200) -> list:
    """管理端退款台账（只读）：退款单 + 订单 + 用户信息"""
    sql = """SELECT r.id, r.order_id, r.user_id, r.out_refund_no, r.refund_fen,
                    r.reason, r.status, r.refund_id, r.created_at, r.updated_at,
                    o.out_trade_no, o.plan, o.period, o.months, o.channel,
                    o.status AS order_status,
                    u.username, u.email, u.display_name
             FROM refunds r
             LEFT JOIN orders o ON o.id = r.order_id
             LEFT JOIN users u ON u.id = r.user_id
             WHERE 1 = 1"""
    params: list = []
    if status:
        sql += " AND r.status = ?"
        params.append(status)
    if keyword:
        kw = f"%{keyword}%"
        sql += """ AND (u.username LIKE ? OR u.email LIKE ?
                   OR r.out_refund_no LIKE ? OR o.out_trade_no LIKE ?)"""
        params.extend([kw, kw, kw, kw])
    sql += " ORDER BY r.created_at DESC LIMIT ?"
    params.append(max(1, min(int(limit), 1000)))
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def admin_refund_summary() -> dict:
    """退款台账汇总：全量按状态计数与退款金额（分）"""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT status, COUNT(*) AS cnt, COALESCE(SUM(refund_fen), 0) AS fen
               FROM refunds GROUP BY status"""
        ).fetchall()
    by_status = {
        row["status"]: {"count": int(row["cnt"]), "fen": int(row["fen"])}
        for row in rows
    }
    success = by_status.get("SUCCESS", {"count": 0, "fen": 0})
    return {
        "total": sum(v["count"] for v in by_status.values()),
        "success_count": success["count"],
        "success_fen": success["fen"],
        "processing_count": by_status.get("PROCESSING", {"count": 0})["count"],
        "abnormal_count": by_status.get("ABNORMAL", {"count": 0})["count"],
        "by_status": by_status,
    }


def admin_delete_paper(paper_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute("SELECT filepath FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if row and row[0]:
            try:
                import os
                if os.path.exists(row[0]):
                    os.remove(row[0])
            except Exception:
                pass
        conn.execute("DELETE FROM extractions WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM paper_profiles WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM paper_retrieval_cache WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM paper_comparison_columns WHERE paper_id = ?", (paper_id,))
        cursor = conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
        conn.commit()
        return cursor.rowcount > 0

def get_comparison_by_id(comparison_id: str):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM comparison_history WHERE id = ?", (comparison_id,)
        ).fetchone()
        return dict(row) if row else None

def update_comparison_report(comparison_id: str, report: str) -> None:
    """保存用户编辑后的整篇对比报告"""
    with get_connection() as conn:
        conn.execute(
            """UPDATE comparison_history
               SET edited_result = ?, edited_at = ?
               WHERE id = ?""",
            (report, datetime.now().isoformat(), comparison_id),
        )
        conn.commit()


def delete_comparison(comparison_id: str) -> bool:
    """删除一条对比历史记录"""
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM comparison_history WHERE id = ?", (comparison_id,)
        )
        conn.commit()
        return cursor.rowcount > 0


def get_cached_comparison(cache_key: str) -> dict | None:
    """读取对比结果集合级缓存；未命中或过期返回 None（fail-open）。"""
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT report, citations, created_at FROM comparison_result_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        created_ts = datetime.fromisoformat(row["created_at"]).timestamp()
        if time.time() - created_ts > COMPARISON_RESULT_CACHE_TTL_SECONDS:
            return None
        return {
            "report": row["report"],
            "citations": json.loads(row["citations"]),
        }
    except Exception as exc:
        logger.warning(f"Comparison cache read failed (fail-open): {exc}")
        return None


def save_cached_comparison(cache_key: str, paper_ids: list, lang: str, report: str, citations: dict) -> None:
    """写入对比结果集合级缓存；同键覆盖（fail-open）。"""
    try:
        now = datetime.now().isoformat()
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO comparison_result_cache
                   (cache_key, paper_ids, lang, report, citations, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(cache_key) DO UPDATE SET
                       report = excluded.report,
                       citations = excluded.citations,
                       updated_at = excluded.updated_at""",
                (cache_key, json.dumps(paper_ids, ensure_ascii=False), lang,
                 report, json.dumps(citations, ensure_ascii=False), now, now),
            )
            conn.commit()
    except Exception as exc:
        logger.warning(f"Comparison cache write failed (fail-open): {exc}")


def delete_cached_comparison(cache_key: str) -> bool:
    """删除指定的对比结果缓存条目（失败结果作废用）；失败时 fail-open 返回 False。"""
    try:
        with get_connection() as conn:
            cursor = conn.execute(
                "DELETE FROM comparison_result_cache WHERE cache_key = ?", (cache_key,)
            )
            conn.commit()
            return cursor.rowcount > 0
    except Exception as exc:
        logger.warning(f"Comparison cache delete failed (fail-open): {exc}")
        return False


def clear_comparison_cache() -> int:
    """清空对比结果集合级缓存（运维/测试用）。返回删除行数。"""
    try:
        with get_connection() as conn:
            cursor = conn.execute("DELETE FROM comparison_result_cache")
            conn.commit()
            return cursor.rowcount
    except Exception as exc:
        logger.warning(f"Comparison cache clear failed: {exc}")
        return 0


def get_paper_profile(paper_id: str, signature: str = "") -> str | None:
    """读取论文档案摘要；不存在返回 None（fail-open）。

    传入 signature 时做签名校验：档案由旧版本或论文内容变化后写入时视为未命中。
    """
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT digest, signature FROM paper_profiles WHERE paper_id = ?",
                (paper_id,),
            ).fetchone()
        if not row:
            return None
        if signature and (row["signature"] or "") != signature:
            return None
        return row["digest"]
    except Exception as exc:
        logger.warning(f"Paper profile read failed (fail-open): {exc}")
        return None


def save_paper_profile(paper_id: str, user_id: str, digest: str, signature: str = "") -> None:
    """写入论文档案摘要；同键覆盖（fail-open）。"""
    try:
        now = datetime.now().isoformat()
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO paper_profiles (paper_id, user_id, digest, signature, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(paper_id) DO UPDATE SET
                       digest = excluded.digest,
                       signature = excluded.signature,
                       updated_at = excluded.updated_at""",
                (paper_id, user_id, digest, signature, now, now),
            )
            conn.commit()
    except Exception as exc:
        logger.warning(f"Paper profile write failed (fail-open): {exc}")


def clear_paper_profiles() -> int:
    """清空论文档案（运维/测试用）。返回删除行数。"""
    try:
        with get_connection() as conn:
            cursor = conn.execute("DELETE FROM paper_profiles")
            conn.commit()
            return cursor.rowcount
    except Exception as exc:
        logger.warning(f"Paper profile clear failed: {exc}")
        return 0


def get_cached_paper_chunks(paper_id: str, user_id: str, signature: str) -> list | None:
    """读取论文级检索片段缓存；未命中或签名不符返回 None（fail-open）。"""
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT chunks, signature FROM paper_retrieval_cache WHERE paper_id = ? AND user_id = ?",
                (paper_id, user_id),
            ).fetchone()
        if not row or (row["signature"] or "") != signature:
            return None
        return json.loads(row["chunks"])
    except Exception as exc:
        logger.warning(f"Paper chunk cache read failed (fail-open): {exc}")
        return None


def save_cached_paper_chunks(paper_id: str, user_id: str, signature: str, chunks: list) -> None:
    """写入论文级检索片段缓存；同键覆盖（fail-open）。"""
    try:
        now = datetime.now().isoformat()
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO paper_retrieval_cache
                   (paper_id, user_id, signature, chunks, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(paper_id, user_id) DO UPDATE SET
                       signature = excluded.signature,
                       chunks = excluded.chunks,
                       updated_at = excluded.updated_at""",
                (paper_id, user_id, signature, json.dumps(chunks, ensure_ascii=False), now, now),
            )
            conn.commit()
    except Exception as exc:
        logger.warning(f"Paper chunk cache write failed (fail-open): {exc}")


def get_cached_paper_column(paper_id: str, lang: str, signature: str) -> dict | None:
    """读取论文对比列缓存；未命中或签名不符返回 None（fail-open）。"""
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT cells, signature FROM paper_comparison_columns WHERE paper_id = ? AND lang = ?",
                (paper_id, lang),
            ).fetchone()
        if not row or (row["signature"] or "") != signature:
            return None
        return json.loads(row["cells"])
    except Exception as exc:
        logger.warning(f"Paper column cache read failed (fail-open): {exc}")
        return None


def save_cached_paper_column(paper_id: str, user_id: str, lang: str, signature: str, cells: dict) -> None:
    """写入论文对比列缓存；同键覆盖（fail-open）。"""
    try:
        now = datetime.now().isoformat()
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO paper_comparison_columns
                   (paper_id, user_id, signature, lang, cells, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(paper_id, lang) DO UPDATE SET
                       user_id = excluded.user_id,
                       signature = excluded.signature,
                       cells = excluded.cells,
                       updated_at = excluded.updated_at""",
                (paper_id, user_id, signature, lang, json.dumps(cells, ensure_ascii=False), now, now),
            )
            conn.commit()
    except Exception as exc:
        logger.warning(f"Paper column cache write failed (fail-open): {exc}")


def clear_paper_caches() -> int:
    """清空论文级缓存（检索片段 + 对比列，运维/测试用）。返回删除行数。"""
    deleted = 0
    try:
        with get_connection() as conn:
            deleted += conn.execute("DELETE FROM paper_retrieval_cache").rowcount
            deleted += conn.execute("DELETE FROM paper_comparison_columns").rowcount
            conn.commit()
    except Exception as exc:
        logger.warning(f"Paper cache clear failed: {exc}")
    return deleted


def list_comparisons(user_id: str, limit: int = 50) -> list[dict]:
    """列出用户最近的对比历史（含编辑信息）"""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT id, paper_ids, comparison_result, edited_result, edited_at, compare_time
               FROM comparison_history
               WHERE user_id = ?
               ORDER BY compare_time DESC LIMIT ?""",
            (user_id, limit),
        ).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            d["paper_ids"] = json.loads(d["paper_ids"])
            d["comparison_result"] = json.loads(d["comparison_result"])
            result.append(d)
        return result




# === 抽取模板管理 ===




def ensure_domain_templates():
    """按领域包生成系统抽取模板（幂等）。

    每个领域包就是一个系统模板：名称/描述/分类/字段全部来自
    domains/<name>/（schema.json 为字段的唯一来源）。
    旧版硬编码的领域化默认模板（is_system=1 且未关联领域包）会被清除。
    """
    from src.domains import list_domains, load_domain

    with get_connection() as conn:
        legacy = conn.execute(
            "SELECT id FROM extraction_templates WHERE is_system = 1 AND (domain IS NULL OR domain = '')"
        ).fetchall()
        for row in legacy:
            legacy_id = row["id"]
            cat_ids = [r["id"] for r in conn.execute(
                "SELECT id FROM extraction_categories WHERE template_id = ?", (legacy_id,)
            ).fetchall()]
            for cat_id in cat_ids:
                conn.execute("DELETE FROM extraction_fields WHERE category_id = ?", (cat_id,))
            conn.execute("DELETE FROM extraction_categories WHERE template_id = ?", (legacy_id,))
            conn.execute("DELETE FROM extraction_templates WHERE id = ?", (legacy_id,))
        if legacy:
            logger.info("已清除 %d 个旧版硬编码系统模板", len(legacy))

        for pack_name in list_domains():
            try:
                pack = load_domain(pack_name)
            except Exception as exc:  # noqa: BLE001 - 单个领域包损坏不阻塞启动
                logger.warning("跳过损坏的领域包 %s: %s", pack_name, exc)
                continue

            exists = conn.execute(
                "SELECT id FROM extraction_templates WHERE is_system = 1 AND domain = ?",
                (pack.name,),
            ).fetchone()
            if exists:
                continue

            now = datetime.now().isoformat()
            cursor = conn.execute(
                """INSERT INTO extraction_templates
                   (user_id, name, description, is_default, is_system, domain, created_at, updated_at)
                   VALUES (NULL, ?, ?, 1, 1, ?, ?, ?)""",
                (pack.display_name("zh"), pack.description("zh"), pack.name, now, now),
            )
            template_id = cursor.lastrowid

            sort_cat = 0
            for cat_name, fields in pack.schema.items():
                cat_cursor = conn.execute(
                    "INSERT INTO extraction_categories (template_id, name, sort_order) VALUES (?, ?, ?)",
                    (template_id, cat_name, sort_cat),
                )
                cat_id = cat_cursor.lastrowid
                sort_cat += 1
                for sort_field, (field_name, field_desc) in enumerate(fields.items()):
                    conn.execute(
                        "INSERT INTO extraction_fields (category_id, name, description, sort_order) VALUES (?, ?, ?, ?)",
                        (cat_id, field_name, field_desc, sort_field),
                    )
            logger.info("已从领域包 %s 生成系统模板（id=%s）", pack.name, template_id)
        conn.commit()


def list_templates(user_id: str):
    """列出用户可用的所有模板（系统 + 自定义）"""
    ensure_default_template()
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT id, name, description, is_default, is_system, created_at, updated_at
               FROM extraction_templates
               WHERE is_system = 1 OR user_id = ?
               ORDER BY is_system DESC, created_at ASC""",
            (user_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_template(template_id: int, user_id: str = None):
    """获取模板较详情（含分类和字段）"""
    with get_connection() as conn:
        tpl = conn.execute(
            "SELECT * FROM extraction_templates WHERE id = ?", (template_id,)
        ).fetchone()
        if not tpl:
            return None
        tpl = dict(tpl)
        
        # Permission check
        if not tpl["is_system"] and user_id and tpl["user_id"] != user_id:
            return None
        
        categories = []
        cat_rows = conn.execute(
            "SELECT * FROM extraction_categories WHERE template_id = ? ORDER BY sort_order, id",
            (template_id,)
        ).fetchall()
        for cat in cat_rows:
            cat_dict = dict(cat)
            field_rows = conn.execute(
                "SELECT * FROM extraction_fields WHERE category_id = ? ORDER BY sort_order, id",
                (cat["id"],)
            ).fetchall()
            cat_dict["fields"] = [dict(f) for f in field_rows]
            categories.append(cat_dict)
        
        tpl["categories"] = categories
        return tpl


def get_template_schema(template_id: int, user_id: str = None) -> dict:
    """获取模板的 JSON schema 格式（用于prompt）"""
    tpl = get_template(template_id, user_id)
    if not tpl:
        return {}
    schema = {}
    for cat in tpl["categories"]:
        cat_schema = {}
        for field in cat["fields"]:
            cat_schema[field["name"]] = field["description"]
        schema[cat["name"]] = cat_schema
    return schema


def create_template(user_id: str, name: str, description: str, categories: list) -> int:
    """创建自定义模板
    categories = [{"name": "...", "fields": [{"name": "...", "description": "..."}]}]
    """
    now = datetime.now().isoformat()
    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO extraction_templates
               (user_id, name, description, is_default, is_system, created_at, updated_at)
               VALUES (?, ?, ?, 0, 0, ?, ?)""",
            (user_id, name, description, now, now)
        )
        template_id = cursor.lastrowid
        
        for sort_cat, cat in enumerate(categories):
            cat_cursor = conn.execute(
                "INSERT INTO extraction_categories (template_id, name, sort_order) VALUES (?, ?, ?)",
                (template_id, cat["name"], sort_cat)
            )
            cat_id = cat_cursor.lastrowid
            
            for sort_field, field in enumerate(cat.get("fields", [])):
                conn.execute(
                    "INSERT INTO extraction_fields (category_id, name, description, sort_order) VALUES (?, ?, ?, ?)",
                    (cat_id, field["name"], field.get("description", ""), sort_field)
                )
        
        conn.commit()
        return template_id


def update_template(template_id: int, user_id: str, name: str = None, description: str = None, categories: list = None) -> bool:
    """更新模板，SYSTEMER 模板不可修改"""
    with get_connection() as conn:
        tpl = conn.execute(
            "SELECT * FROM extraction_templates WHERE id = ?", (template_id,)
        ).fetchone()
        if not tpl or tpl["is_system"]:
            return False
        if tpl["user_id"] != user_id:
            return False
        
        now = datetime.now().isoformat()
        updates = []
        params = []
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if updates:
            updates.append("updated_at = ?")
            params.append(now)
            params.append(template_id)
            conn.execute(f"UPDATE extraction_templates SET {', '.join(updates)} WHERE id = ?", params)
        
        if categories is not None:
            # Delete old categories and fields
            conn.execute(
                "DELETE FROM extraction_fields WHERE category_id IN "
                "(SELECT id FROM extraction_categories WHERE template_id = ?)",
                (template_id,)
            )
            conn.execute("DELETE FROM extraction_categories WHERE template_id = ?", (template_id,))
            
            for sort_cat, cat in enumerate(categories):
                cat_cursor = conn.execute(
                    "INSERT INTO extraction_categories (template_id, name, sort_order) VALUES (?, ?, ?)",
                    (template_id, cat["name"], sort_cat)
                )
                cat_id = cat_cursor.lastrowid
                
                for sort_field, field in enumerate(cat.get("fields", [])):
                    conn.execute(
                        "INSERT INTO extraction_fields (category_id, name, description, sort_order) VALUES (?, ?, ?, ?)",
                        (cat_id, field["name"], field.get("description", ""), sort_field)
                    )
        
        conn.commit()
        return True


def delete_template(template_id: int, user_id: str) -> bool:
    """删除自定义模板，SYSTEMER 不可删"""
    with get_connection() as conn:
        tpl = conn.execute(
            "SELECT * FROM extraction_templates WHERE id = ?", (template_id,)
        ).fetchone()
        if not tpl or tpl["is_system"]:
            return False
        if tpl["user_id"] != user_id:
            return False
        
        conn.execute("DELETE FROM extraction_templates WHERE id = ?", (template_id,))
        conn.commit()
        return True


def count_user_templates(user_id: str) -> int:
    """统计用户自定义模板数量"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM extraction_templates WHERE user_id = ? AND is_system = 0",
            (user_id,)
        ).fetchone()
        return row["cnt"]


def save_eval_result(user_id, target_type, target_id, eval_type, result):
    with get_connection() as conn:
        overall = result.get("overall", result.get("consistency", result.get("hallucination_score", 0)))
        tw = result.get("trustworthiness", {})
        level = tw.get("level", "") if isinstance(tw, dict) else ""
        cursor = conn.execute(
            "INSERT INTO eval_results (user_id, target_type, target_id, eval_type, result_json, overall_score, trustworthiness_level, evaluated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, target_type, target_id, eval_type, json.dumps(result, ensure_ascii=False), overall, level, datetime.now().isoformat())
        )
        conn.commit()
        return cursor.lastrowid


def get_eval_results(user_id="", target_type="", target_id="", limit=50):
    with get_connection() as conn:
        conditions = []
        params = []
        if user_id:
            conditions.append("user_id = ?")
            params.append(user_id)
        if target_type:
            conditions.append("target_type = ?")
            params.append(target_type)
        if target_id:
            conditions.append("target_id = ?")
            params.append(target_id)
        where = ""
        if conditions:
            where = "WHERE " + " AND ".join(conditions)
        params.append(limit)
        rows = conn.execute(
            f"SELECT * FROM eval_results {where} ORDER BY evaluated_at DESC LIMIT ?", params
        ).fetchall()
        results = []
        for row in rows:
            record = dict(row)
            try:
                record["result"] = json.loads(record["result_json"])
            except Exception:
                record["result"] = {}
            results.append(record)
        return results


def get_eval_summary(user_id=""):
    with get_connection() as conn:
        where = ""
        params = []
        if user_id:
            where = "WHERE user_id = ?"
            params.append(user_id)
        total = conn.execute(f"SELECT COUNT(*) FROM eval_results {where}", params).fetchone()[0]
        avg_row = conn.execute(f"SELECT AVG(overall_score) FROM eval_results {where}", params).fetchone()
        avg_score = round(avg_row[0], 2) if avg_row[0] is not None else 0
        type_stats = {}
        rows = conn.execute(
            f"SELECT eval_type, COUNT(*), AVG(overall_score) FROM eval_results {where} GROUP BY eval_type", params
        ).fetchall()
        for row in rows:
            type_stats[row[0]] = {"count": row[1], "avg_score": round(row[2], 2)}
        level_dist = {}
        rows = conn.execute(
            f"SELECT trustworthiness_level, COUNT(*) FROM eval_results {where} GROUP BY trustworthiness_level", params
        ).fetchall()
        for row in rows:
            level_dist[row[0] or "unknown"] = row[1]
    return {"total_evaluations": total, "average_score": avg_score, "by_type": type_stats, "by_trustworthiness": level_dist}


# === 支付订单与退款 ===

def _migrate_add_template_domain(conn):
    """为 extraction_templates 增加 domain 列（记录系统模板来自哪个领域包）"""
    columns = [row[1] for row in conn.execute("PRAGMA table_info(extraction_templates)").fetchall()]
    if "domain" not in columns:
        conn.execute("ALTER TABLE extraction_templates ADD COLUMN domain TEXT DEFAULT ''")
        print("[DB Migration] Added domain to extraction_templates")


def _migrate_add_channel_column(conn):
    """为旧版 orders 表补充 channel 列（幂等迁移）"""
    table_exists = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='orders'"
    ).fetchone()
    if not table_exists:
        return
    columns = [row[1] for row in conn.execute("PRAGMA table_info(orders)").fetchall()]
    if "channel" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN channel TEXT DEFAULT 'wechat'")
        print("[DB Migration] Added channel to orders")


def create_payment_order(user_id: str, out_trade_no: str, description: str,
                         amount_fen: int, plan: str, time_expire: str = "",
                         channel: str = "wechat", period: str = "",
                         months: int = 0) -> dict:
    """创建支付订单（本地状态 PENDING）"""
    order_id = str(uuid.uuid4())
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO orders
               (id, user_id, out_trade_no, description, amount_fen, plan, channel,
                status, code_url, transaction_id, time_expire, notify_raw, paid_at,
                period, months, plan_expires_at, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', '', '', ?, '', '', ?, ?, '', ?, ?)""",
            (order_id, user_id, out_trade_no, description, amount_fen, plan, channel,
             time_expire, period, months, now, now),
        )
        conn.commit()
    return get_payment_order(order_id)


def get_payment_order(order_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        return dict(row) if row else None


def get_payment_order_by_out_trade_no(out_trade_no: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE out_trade_no = ?", (out_trade_no,)
        ).fetchone()
        return dict(row) if row else None


def list_payment_orders(user_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def count_user_orders_since(user_id: str, since_iso: str) -> int:
    """统计用户在 since_iso 之后创建的订单数（下单防刷限流用）"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = ? AND created_at >= ?",
            (user_id, since_iso),
        ).fetchone()
        return int(row[0]) if row else 0


def count_user_refunds_since(user_id: str, since_iso: str) -> int:
    """统计用户在 since_iso 之后发起的退款单数（退款防刷限流用）"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM refunds WHERE user_id = ? AND created_at >= ?",
            (user_id, since_iso),
        ).fetchone()
        return int(row[0]) if row else 0


def update_payment_order(order_id: str, **fields) -> dict:
    """按字段名更新订单（status/code_url/transaction_id/notify_raw/paid_at）"""
    if not fields:
        return get_payment_order(order_id)
    allowed = {"status", "code_url", "transaction_id", "notify_raw", "paid_at"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_payment_order(order_id)
    updates["updated_at"] = datetime.now().isoformat()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [order_id]
    with get_connection() as conn:
        conn.execute(f"UPDATE orders SET {set_clause} WHERE id = ?", values)
        conn.commit()
    return get_payment_order(order_id)


def list_expired_pending_orders(now_iso: str) -> list[dict]:
    """返回已超过支付结束时间的 PENDING 订单（time_expire 为 rfc3339 东八区）"""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE status = 'PENDING' AND time_expire != '' AND time_expire < ?",
            (now_iso,),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_payment_order_paid(out_trade_no: str, transaction_id: str, notify_raw: str) -> Optional[dict]:
    """支付成功回调：将订单置为 PAID 并同步升级用户套餐（幂等）。
    时长型订单顺延叠加到期时间；仅真正的一次性套餐（企业版 once）置为永久。
    设计月费/年费之前的存量订单（months==0 且无 period）按套餐周期回推时长，
    不会因为缺列而被当成终身会员（见 resolve_order_months）。
    已退款订单不再受理：微信回调会重试，避免退款后又被改回 PAID 并重新授予会员。"""
    from src.services.payment import compute_renewed_expire, resolve_order_months
    order = get_payment_order_by_out_trade_no(out_trade_no)
    if not order:
        return None
    if order["status"] == "REFUNDED" or order_has_success_refund(order["id"]):
        return order
    # paid_at 是会员到期时间的起算基准，统一按东八区语义存储：必须用
    # aware 的北京时间，否则在 UTC 主机上（CI / 云服务器）它会被
    # _parse_iso/add_months 按错误的时区解读，产生 8 小时偏移。
    now_dt = datetime.now(timezone(timedelta(hours=8)))
    now = now_dt.isoformat()
    months = resolve_order_months(order)
    with get_connection() as conn:
        if order["status"] != "PAID":
            conn.execute(
                """UPDATE orders SET status = 'PAID', transaction_id = ?,
                   notify_raw = ?, paid_at = ?, updated_at = ? WHERE id = ?""",
                (transaction_id, notify_raw, now, now, order["id"]),
            )
            if months > 0:
                user_row = conn.execute(
                    "SELECT plan_expires_at FROM users WHERE id = ?", (order["user_id"],)
                ).fetchone()
                base_expire = (user_row["plan_expires_at"] or "") if user_row else ""
                # 显式传入同一个 now，保证 paid_at 与到期时间来自同一时刻
                #（也避免两次取 now 在秒边界附近的竞态）
                new_expire = compute_renewed_expire(base_expire, months, now=now_dt)
                conn.execute(
                    "UPDATE users SET plan = ?, plan_expires_at = ?, updated_at = ? WHERE id = ?",
                    (order["plan"], new_expire, now, order["user_id"]),
                )
                conn.execute(
                    "UPDATE orders SET plan_expires_at = ? WHERE id = ?",
                    (new_expire, order["id"]),
                )
            else:
                conn.execute(
                    "UPDATE users SET plan = ?, plan_expires_at = '', updated_at = ? WHERE id = ?",
                    (order["plan"], now, order["user_id"]),
                )
            conn.commit()
    return get_payment_order_by_out_trade_no(out_trade_no)


def create_refund(order_id: str, user_id: str, out_refund_no: str,
                  refund_fen: int, reason: str = "") -> dict:
    """创建退款单（本地状态 PROCESSING）"""
    refund_id = str(uuid.uuid4())
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO refunds
               (id, order_id, user_id, out_refund_no, refund_fen, reason,
                status, refund_id, refund_raw, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'PROCESSING', '', '', ?, ?)""",
            (refund_id, order_id, user_id, out_refund_no, refund_fen, reason, now, now),
        )
        conn.commit()
    return get_refund(refund_id)


def get_refund(refund_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
        return dict(row) if row else None


def get_refund_by_out_refund_no(out_refund_no: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM refunds WHERE out_refund_no = ?", (out_refund_no,)
        ).fetchone()
        return dict(row) if row else None


def list_refunds_by_order(order_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM refunds WHERE order_id = ? ORDER BY created_at ASC", (order_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def list_pending_refunds(limit: int = 50) -> list[dict]:
    """返回仍在处理中的退款单（供周期性对账使用）"""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM refunds WHERE status = 'PROCESSING'"
            " ORDER BY created_at ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def order_has_success_refund(order_id: str) -> bool:
    """该订单是否已有成功退款单"""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM refunds WHERE order_id = ? AND status = 'SUCCESS' LIMIT 1",
            (order_id,),
        ).fetchone()
        return bool(row)


def list_paid_orders_with_success_refund(limit: int = 100) -> list[dict]:
    """返回「退款单已成功但订单仍是 PAID」的漂移订单（历史回调漏处理，供对账修复）"""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT * FROM orders o
               WHERE o.status = 'PAID' AND EXISTS (
                   SELECT 1 FROM refunds r WHERE r.order_id = o.id AND r.status = 'SUCCESS'
               )
               ORDER BY o.paid_at ASC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def order_has_usage_after(order: dict) -> bool:
    """订单 paid_at 之后是否发生过消耗型操作（抽取/对比/对话/上传）"""
    paid_at = order.get("paid_at") or ""
    if not paid_at:
        return False
    user_id = order["user_id"]
    paid_day = paid_at[:10]
    with get_connection() as conn:
        row = conn.execute(
            """SELECT COUNT(*) FROM user_usage
               WHERE user_id = ? AND action IN
               ('extractions_per_day','comparisons_per_day','chat_messages_per_day','papers')
               AND period_start > ? AND count > 0""",
            (user_id, paid_day),
        ).fetchone()
        if row and row[0]:
            return True
        # 支付当天的用量只精确到天，改用带时间戳的表判断先后
        for sql in (
            "SELECT COUNT(*) FROM papers WHERE user_id = ? AND upload_time > ?",
            """SELECT COUNT(*) FROM extractions e JOIN papers p ON e.paper_id = p.id
               WHERE p.user_id = ? AND e.extract_time > ?""",
            "SELECT COUNT(*) FROM comparison_history WHERE user_id = ? AND compare_time > ?",
            """SELECT COUNT(*) FROM chat_history h JOIN chat_sessions s ON h.session_id = s.id
               WHERE s.user_id = ? AND h.role = 'user' AND h.timestamp > ?""",
        ):
            if conn.execute(sql, (user_id, paid_at)).fetchone()[0]:
                return True
        return False


def update_refund(refund_row_id: str, **fields) -> Optional[dict]:
    """按字段名更新退款单（status/refund_id/refund_raw）"""
    if not fields:
        return get_refund(refund_row_id)
    allowed = {"status", "refund_id", "refund_raw"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_refund(refund_row_id)
    updates["updated_at"] = datetime.now().isoformat()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [refund_row_id]
    with get_connection() as conn:
        conn.execute(f"UPDATE refunds SET {set_clause} WHERE id = ?", values)
        conn.commit()
    return get_refund(refund_row_id)


def mark_refund_success(out_refund_no: str, refund_id: str, refund_raw: str) -> Optional[dict]:
    """退款成功：更新退款单为 SUCCESS，订单置为 REFUNDED，重算用户会员到期时间（幂等）。"""
    from src.services.payment import compute_renewed_expire
    refund = get_refund_by_out_refund_no(out_refund_no)
    if not refund:
        return None
    now = datetime.now().isoformat()
    with get_connection() as conn:
        if refund["status"] != "SUCCESS":
            conn.execute(
                """UPDATE refunds SET status = 'SUCCESS', refund_id = ?,
                   refund_raw = ?, updated_at = ? WHERE id = ?""",
                (refund_id, refund_raw, now, refund["id"]),
            )
            _revoke_order_membership(conn, refund["order_id"], refund["user_id"], now)
            conn.commit()
    return get_refund_by_out_refund_no(out_refund_no)


def _recompute_user_expiry(conn, user_id: str, now: str) -> None:
    """重放用户所有已支付且未退款的订单，重算 plan_expires_at。

    时长型订单按 paid_at 升序顺延叠加，起点是该单的支付时间而不是当前时间：
    否则每次重算都会把旧订单的时长重新从今天算起，会员被无限顺延。
    只有真正的一次性套餐（如企业版 once）才把到期时间置空（永久）。
    """
    from src.services.payment import add_months, resolve_order_months
    rows = conn.execute(
        """SELECT plan, period, months, paid_at FROM orders
           WHERE user_id = ? AND status = 'PAID'
           ORDER BY paid_at ASC""",
        (user_id,),
    ).fetchall()
    if not rows:
        conn.execute(
            "UPDATE users SET plan = 'free', plan_expires_at = '', updated_at = ? WHERE id = ?",
            (now, user_id),
        )
        return
    expires = ""
    permanent_plan = ""
    for row in rows:
        months = resolve_order_months(row)
        if months > 0:
            expires = add_months(expires or (row["paid_at"] or now), months)
        else:
            permanent_plan = row["plan"]
    if expires:
        conn.execute(
            "UPDATE users SET plan = ?, plan_expires_at = ?, updated_at = ? WHERE id = ?",
            (permanent_plan or "pro", expires, now, user_id),
        )
    else:
        conn.execute(
            "UPDATE users SET plan = ?, plan_expires_at = '', updated_at = ? WHERE id = ?",
            (permanent_plan, now, user_id),
        )

def _revoke_order_membership(conn, order_id: str, user_id: str, now: str) -> None:
    """订单置为已退款并按剩余有效订单重算会员时长（由调用方负责 commit）"""
    conn.execute(
        "UPDATE orders SET status = 'REFUNDED', updated_at = ? WHERE id = ?",
        (now, order_id),
    )
    _recompute_user_expiry(conn, user_id, now)


def revoke_order_membership(order_id: str, user_id: str) -> None:
    """退款申请受理即撤销该订单授予的会员时长，不等渠道到账"""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        _revoke_order_membership(conn, order_id, user_id, now)
        conn.commit()


def restore_order_membership(order_id: str, user_id: str) -> None:
    """退款最终失败（异常/关闭）时恢复该订单会员时长，按有效订单重新重算套餐"""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET status = 'PAID', updated_at = ? WHERE id = ?",
            (now, order_id),
        )
        _recompute_user_expiry(conn, user_id, now)
        conn.commit()


def recompute_user_membership(user_id: str) -> None:
    """按有效（已支付未退款）订单重算用户套餐与到期时间，供对账与运维修复调用"""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        _recompute_user_expiry(conn, user_id, now)
        conn.commit()


def _migrate_add_plan_columns(conn):
    """为会员到期时间与计费周期补充列（幂等迁移）"""
    migrations = [
        ("users", "plan_expires_at TEXT DEFAULT ''"),
        ("orders", "period TEXT DEFAULT ''"),
        ("orders", "months INTEGER DEFAULT 0"),
        ("orders", "plan_expires_at TEXT DEFAULT ''"),
    ]
    for table, col_def in migrations:
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not table_exists:
            continue
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        col_name = col_def.split()[0]
        if col_name not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
            print(f"[DB Migration] Added {col_name} to {table}")
