# -*- coding: utf-8 -*-
"""领域包命令行工具。

用法::

    python -m src.domains list                # 列出所有领域包
    python -m src.domains show legal-cases    # 查看某个领域包的完整配置
    python -m src.domains validate            # 校验全部领域包
    python -m src.domains validate legal-cases
    python -m src.domains prompt legal-cases extraction zh   # 渲染并打印 prompt

本模块只依赖标准库，可在未安装项目依赖时运行。
"""
from __future__ import annotations

import argparse
import json
import sys

from src.domains.pack import (
    DOMAINS_DIR,
    ENV_VAR,
    PROMPT_KINDS,
    DomainPackError,
    active_domain_name,
    list_domains,
    load_domain,
)


def _cmd_list(_args: argparse.Namespace) -> int:
    names = list_domains()
    if not names:
        print(f"未找到任何领域包（目录: {DOMAINS_DIR}）")
        return 1
    active = active_domain_name()
    print(f"领域包目录: {DOMAINS_DIR}")
    print(f"当前激活（{ENV_VAR}）: {active}\n")
    width = max(len(n) for n in names)
    for name in names:
        try:
            pack = load_domain(name)
        except DomainPackError as exc:
            print(f"  {name:<{width}}  ✗ {exc}")
            continue
        mark = "*" if name == active else " "
        print(f"{mark} {name:<{width}}  v{pack.version:<8} {pack.display_name()}")
        if pack.description():
            print(f"  {'':<{width}}  {pack.description()}")
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    pack = load_domain(args.name)
    print(f"# {pack.name}  v{pack.version}")
    print(f"目录: {pack.root}\n")
    print(f"名称: {pack.display_name()}")
    print(f"描述: {pack.description()}")
    print(f"默认语言: {pack.default_lang}    支持语言: {', '.join(pack.supported_langs)}\n")

    print("## 抽取字段（schema.json）")
    for section, fields in pack.schema.items():
        print(f"  [{section}]")
        for field_name, desc in fields.items():
            print(f"    - {field_name}: {desc}")
    print()

    print("## 对比表格维度")
    for lang in pack.supported_langs:
        print(f"  ({lang}) {', '.join(pack.table_dimensions(lang))}")
    print()

    print("## 检索主题（comparison_queries）")
    for query in pack.comparison_queries:
        print(f"  - {query}")
    print()

    print("## 分块参数")
    print(json.dumps(pack.chunking, ensure_ascii=False, indent=2))
    print()

    print("## 反幻觉规则")
    print(f"  未提及文案: {pack.not_mentioned()!r}")
    print(f"  英文术语阈值: {pack.min_english_terms}")
    print(f"  套话模式({len(pack.hallucination_patterns)}): "
          + ", ".join(pack.hallucination_patterns))
    print()

    print("## Prompt 文件")
    for kind in PROMPT_KINDS:
        path = pack.prompt_path(kind)
        rel = path.relative_to(pack.root) if path else "（缺失）"
        print(f"  {kind:<12} {rel}")

    cases = pack.eval_cases()
    if cases:
        print(f"\n## 评测用例: {len(cases)} 条")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    targets = [args.name] if args.name else list_domains()
    if not targets:
        print(f"未找到任何领域包（目录: {DOMAINS_DIR}）", file=sys.stderr)
        return 1
    failed = 0
    for name in targets:
        try:
            pack = load_domain(name)
            warnings = pack.validate()
        except DomainPackError as exc:
            print(f"✗ {name}: {exc}", file=sys.stderr)
            failed += 1
            continue
        print(f"✓ {name}  v{pack.version}  "
              f"({len(pack.schema)} 分类 / "
              f"{sum(len(f) for f in pack.schema.values())} 字段 / "
              f"{len(pack.table_dimensions())} 维度)")
        for warning in warnings:
            print(f"    ⚠ {warning}")
    return 1 if failed else 0


def _cmd_prompt(args: argparse.Namespace) -> int:
    pack = load_domain(args.name)
    kind = args.kind
    if kind == "extraction":
        text = pack.extraction_prompt(args.lang or None)
    elif kind == "column":
        text = pack.column_prompt(args.lang or None)
    elif kind == "analysis":
        text = pack.analysis_prompt(args.lang or None)
    elif kind == "profile":
        text = pack.profile_prompt(args.lang or None)
    else:  # pragma: no cover - argparse 已限制
        raise DomainPackError(f"未知 prompt 种类: {kind}")
    print(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.domains",
        description="领域包（Domain Pack）管理工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="列出所有领域包").set_defaults(func=_cmd_list)

    show = sub.add_parser("show", help="查看领域包的完整配置")
    show.add_argument("name", help="领域包名称")
    show.set_defaults(func=_cmd_show)

    validate = sub.add_parser("validate", help="校验领域包完整性")
    validate.add_argument("name", nargs="?", help="领域包名称（省略则校验全部）")
    validate.set_defaults(func=_cmd_validate)

    prompt = sub.add_parser("prompt", help="渲染并打印 prompt")
    prompt.add_argument("name", help="领域包名称")
    prompt.add_argument("kind", choices=sorted(PROMPT_KINDS), help="prompt 种类")
    prompt.add_argument("lang", nargs="?", default=None, help="语言（默认领域包默认语言）")
    prompt.set_defaults(func=_cmd_prompt)

    return parser


def _configure_stdio() -> None:
    """Windows 控制台默认 GBK，直接打印 ✓ / 中文会 UnicodeEncodeError。

    统一把标准输出切到 UTF-8，避免在中文 Windows 上崩溃。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):  # pragma: no cover - 极少数流不支持
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except DomainPackError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
