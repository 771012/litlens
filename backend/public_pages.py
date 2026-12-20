# -*- coding: utf-8 -*-
"""公开页与 SPA 回退的路径解析（纯函数，便于单测）"""
from pathlib import Path

# 交给 SPA 壳的路径，与 frontend/src/router/index.js 的路由保持一致
SPA_ROUTES = {
    "/login",
    "/library",
    "/extraction",
    "/comparison",
    "/chat",
    "/profile",
    "/payment",
    "/terms",
    "/privacy",
    "/disclaimer",
}


def resolve_dist_file(dist_root: Path, url_path: str, single_user: bool = False):
    """把 URL 路径解析成 dist 下的静态文件。

    返回 (Path | None, status_code)：
    - (文件, 200) 命中静态文件、目录索引或 SPA 壳
    - (404 页, 404) 未命中，交给 404 页
    - (None, 404) dist 不存在，或所需的 landing.html / 404.html 缺失
    """
    dist_root = Path(dist_root).resolve()
    clean = url_path.strip("/")

    if not clean:
        if single_user:
            # 单机版：根路径直接进应用（SPA 会重定向到 /library），
            # 不展示 litlens.cn 的营销落地页
            shell = dist_root / "index.html"
            return (shell, 200) if shell.is_file() else (None, 404)
        landing = dist_root / "landing.html"
        return (landing, 200) if landing.is_file() else (None, 404)

    candidate = (dist_root / clean).resolve()
    if candidate.is_relative_to(dist_root):
        if candidate.is_file():
            return candidate, 200
        index_file = candidate / "index.html"
        if index_file.is_file():
            return index_file, 200

    if "/" + clean in SPA_ROUTES:
        shell = dist_root / "index.html"
        if shell.is_file():
            return shell, 200

    if single_user:
        # 单机版：features / pricing / blog 等营销静态页不对外提供，
        # 未命中的路径一律回 SPA 壳（应用内 404 页兜底）
        shell = dist_root / "index.html"
        if shell.is_file():
            return shell, 200

    not_found = dist_root / "404.html"
    if not_found.is_file():
        return not_found, 404
    return None, 404
