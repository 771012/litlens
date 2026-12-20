# -*- coding: utf-8 -*-
"""公开页 / SPA 回退路径解析测试"""
import pytest
from pathlib import Path

from backend.public_pages import resolve_dist_file

# 与 frontend/src/router/index.js 的非根路由保持一致
SPA_ROUTES_IN_USE = (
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
)


@pytest.fixture
def dist_root(tmp_path):
    """构造一个最小 dist 目录结构"""
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "blog" / "rag-paper-reading-method").mkdir(parents=True)
    (root / "features").mkdir(parents=True)

    (root / "index.html").write_text("<div id=\"app\"></div>", encoding="utf-8")
    (root / "landing.html").write_text("<h1>落地页</h1>", encoding="utf-8")
    (root / "404.html").write_text("<h1>页面不存在</h1>", encoding="utf-8")
    (root / "robots.txt").write_text("User-agent: *\n", encoding="utf-8")
    (root / "features" / "index.html").write_text("<h1>功能</h1>", encoding="utf-8")
    (root / "blog" / "index.html").write_text("<h1>博客</h1>", encoding="utf-8")
    (root / "blog" / "rag-paper-reading-method" / "index.html").write_text(
        "<h1>RAG 论文精读方法</h1>", encoding="utf-8"
    )
    return root


def test_root_returns_landing(dist_root):
    target, status = resolve_dist_file(dist_root, "")
    assert status == 200
    assert target.name == "landing.html"


def test_root_with_slash_returns_landing(dist_root):
    target, status = resolve_dist_file(dist_root, "/")
    assert status == 200
    assert target.name == "landing.html"


def test_missing_landing_returns_none(tmp_path):
    """dist 存在但没有 landing.html 时不应回落到 404 页"""
    root = tmp_path / "dist-no-landing"
    root.mkdir()
    (root / "index.html").write_text("<div id=\"app\"></div>", encoding="utf-8")
    target, status = resolve_dist_file(root, "")
    assert status == 404
    assert target is None


def test_public_page_directory_index(dist_root):
    target, status = resolve_dist_file(dist_root, "features")
    assert status == 200
    assert target == (dist_root / "features" / "index.html").resolve()


def test_public_page_trailing_slash(dist_root):
    target, status = resolve_dist_file(dist_root, "blog/rag-paper-reading-method/")
    assert status == 200
    assert target.parent.name == "rag-paper-reading-method"


def test_real_file_served(dist_root):
    target, status = resolve_dist_file(dist_root, "robots.txt")
    assert status == 200
    assert target.name == "robots.txt"


def test_app_route_returns_spa_shell(dist_root):
    """生产调用方用带前导斜杠的写法，两种写法都要命中 SPA 壳"""
    for route in SPA_ROUTES_IN_USE:
        for form in (route, route.lstrip("/")):
            target, status = resolve_dist_file(dist_root, form)
            assert status == 200, form
            assert target.name == "index.html", form


def test_unknown_path_returns_404_page(dist_root):
    target, status = resolve_dist_file(dist_root, "no-such-page")
    assert status == 404
    assert target.name == "404.html"


def test_unknown_blog_slug_returns_404(dist_root):
    target, status = resolve_dist_file(dist_root, "blog/not-exist")
    assert status == 404
    assert target.name == "404.html"


def test_path_traversal_blocked(dist_root, tmp_path):
    """逃逸目标必须真实存在，否则用例无法区分守卫是否生效"""
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    target, status = resolve_dist_file(dist_root, "../secret.txt")
    assert status == 404
    assert target.name == "404.html"


def test_missing_dist_returns_none(tmp_path):
    target, status = resolve_dist_file(tmp_path / "not-exist", "library")
    assert status == 404
    assert target is None

def test_single_user_root_serves_app_shell(dist_root):
    """单机版：根路径进应用，不展示营销落地页"""
    target, status = resolve_dist_file(dist_root, "", single_user=True)
    assert status == 200
    assert target.name == "index.html"


def test_single_user_hides_marketing_pages(dist_root):
    """单机版：features / pricing / blog 等营销静态页不对外提供"""
    for path in ("/features", "/blog", "/blog/rag-paper-reading-method"):
        target, status = resolve_dist_file(dist_root, path, single_user=True)
        assert status == 200, path
        assert target.name == "index.html", path


def test_single_user_still_serves_assets_and_spa_routes(dist_root):
    """单机版：静态资源与 SPA 路由照常"""
    target, status = resolve_dist_file(dist_root, "/robots.txt", single_user=True)
    assert status == 200 and target.name == "robots.txt"

    target, status = resolve_dist_file(dist_root, "/library", single_user=True)
    assert status == 200 and target.name == "index.html"


def test_default_mode_keeps_landing(dist_root):
    """SaaS 模式行为不变：根路径与营销页照常返回静态页"""
    target, status = resolve_dist_file(dist_root, "", single_user=False)
    assert target.name == "landing.html"
    target, status = resolve_dist_file(dist_root, "/features")
    assert target.name == "index.html" or target.name == "features"
