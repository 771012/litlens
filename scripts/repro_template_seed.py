# -*- coding: utf-8 -*-
"""复现容器内的模板种子异常：用真实 DB 副本跑 ensure_domain_templates。"""
import os
import shutil
import sys
import traceback
from pathlib import Path

PUB = Path(r"D:\VScodeNew\workplace\litlens-public")
SRC_DB = PUB / "data" / "db" / "literature.db"
WORK = Path(r"D:\VScodeNew\workplace\.build-tmp")
WORK.mkdir(parents=True, exist_ok=True)
COPY = WORK / "literature-copy.db"

if not SRC_DB.exists():
    print(f"✗ 容器数据库不存在: {SRC_DB}")
    sys.exit(1)
shutil.copy(SRC_DB, COPY)
print(f"已复制 {SRC_DB.name} ({SRC_DB.stat().st_size} bytes)")

os.environ["SKIP_CONFIG_VALIDATION"] = "1"
sys.path.insert(0, str(PUB))

from tests._dependency_stubs import install_stubs  # noqa: E402

install_stubs()

from src.services import database as db  # noqa: E402

db.DB_PATH = COPY
print("DB_PATH =", db.DB_PATH)

import sqlite3  # noqa: E402

with sqlite3.connect(str(COPY)) as conn:
    cols = [r[1] for r in conn.execute("PRAGMA table_info(extraction_templates)").fetchall()]
    print("extraction_templates 列:", cols)
    rows = conn.execute("SELECT id, name, is_system FROM extraction_templates").fetchall()
    print("现有模板:", rows)

print()
print("=== 执行 ensure_domain_templates ===")
try:
    db.init_db()
    db.ensure_domain_templates()
    print("✓ 成功")
    with sqlite3.connect(str(COPY)) as conn:
        for r in conn.execute(
            "SELECT id, name, domain FROM extraction_templates WHERE is_system=1"
        ).fetchall():
            print("  系统模板:", r)
except Exception:
    traceback.print_exc()
    sys.exit(1)
