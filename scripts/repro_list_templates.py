# -*- coding: utf-8 -*-
"""复现 list_templates 的 500。"""
import os
import shutil
import sys
import traceback
from pathlib import Path

PUB = Path(r"D:\VScodeNew\workplace\litlens-public")
SRC_DB = PUB / "data" / "db" / "literature.db"
WORK = Path(r"D:\VScodeNew\workplace\.build-tmp")
COPY = WORK / "literature-copy2.db"
shutil.copy(SRC_DB, COPY)

os.environ["SKIP_CONFIG_VALIDATION"] = "1"
sys.path.insert(0, str(PUB))

from tests._dependency_stubs import install_stubs  # noqa: E402

install_stubs()

from src.services import database as db  # noqa: E402

db.DB_PATH = COPY

db_text = (PUB / "src" / "services" / "database.py").read_text(encoding="utf-8")
lines = db_text.splitlines()
print("=== list_templates 完整实现 ===")
for i, line in enumerate(lines):
    if line.startswith("def list_templates("):
        for j in range(i, min(i + 40, len(lines))):
            print(f"{j+1}: {lines[j]}")
            if j > i and lines[j].startswith("def "):
                break
        break

print()
print("=== 直接调用 list_templates('local-user') ===")
try:
    templates = db.list_templates("local-user")
    print(f"✓ 成功，{len(templates)} 个模板")
    for t in templates:
        print("  ", t["id"], t["name"], "system" if t["is_system"] else "custom")
except Exception:
    traceback.print_exc()
    sys.exit(1)
