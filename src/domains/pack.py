# -*- coding: utf-8 -*-
"""领域包（Domain Pack）加载器。

一个领域包 = ``domains/`` 下的一个目录，用**纯数据**（JSON + Markdown）描述
「某个垂直领域如何抽取、如何对比」。切换到新领域只需新增一个目录，
不需要修改任何 Python 代码。

目录结构::

    domains/<name>/
    ├── domain.json          # 领域元数据 / 分块参数 / 对比维度 / 反幻觉规则
    ├── schema.json          # 结构化抽取字段（分类 -> 字段 -> 字段说明）
    ├── prompts/
    │   ├── extraction.zh.md # system prompt，含 {{SCHEMA}} 占位符
    │   ├── column.zh.md     # 单篇论文列，含 {{DIMENSIONS}} / {{COLUMN_SKELETON}}
    │   ├── analysis.zh.md   # 深度分析报告
    │   └── profile.zh.md    # 论文级紧凑档案
    └── eval_cases.jsonl     # 可选的评测用例（每行一个 JSON）

语言回退：找不到 ``prompts/xxx.<lang>.md`` 时回退到 ``domain.json`` 的
``default_lang``（默认 ``zh``），因此单语领域包只需提供一种语言。

本模块**只依赖标准库**，可以在没有安装任何第三方依赖的环境里做校验::

    python -m src.domains list
    python -m src.domains show legal-cases
    python -m src.domains validate legal-cases
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# domains/ 位于仓库根目录（src/domains/pack.py -> 上溯三级）
DOMAINS_DIR = Path(__file__).resolve().parent.parent.parent / "domains"

#: 默认领域包。可通过环境变量 ``DOMAIN_PACK`` 覆盖。
DEFAULT_DOMAIN = "ai-papers"
ENV_VAR = "DOMAIN_PACK"

#: 模板占位符。使用 ``{{NAME}}`` 而非 ``{name}``，避免与 prompt 里的
#: 字面花括号（JSON 示例、Markdown 代码块）冲突。
PLACEHOLDER_SCHEMA = "{{SCHEMA}}"
PLACEHOLDER_DIMENSIONS = "{{DIMENSIONS}}"
PLACEHOLDER_COLUMN_SKELETON = "{{COLUMN_SKELETON}}"

#: prompt 种类 -> (文件名前缀, 是否必需)
PROMPT_KINDS = {
    "extraction": True,
    "column": True,
    "analysis": True,
    "profile": True,
}

_VALID_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class DomainPackError(ValueError):
    """领域包缺失、格式错误或校验失败。"""


@dataclass(frozen=True)
class DomainPack:
    """一个已加载并校验通过的领域包。"""

    name: str
    root: Path
    data: dict[str, Any]
    _prompt_cache: dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    # ── 元信息 ────────────────────────────────────────────────

    @property
    def version(self) -> str:
        return str(self.data.get("version", "0.0.0"))

    @property
    def default_lang(self) -> str:
        return str(self.data.get("default_lang") or "zh")

    @property
    def supported_langs(self) -> list[str]:
        langs = self.data.get("supported_langs") or [self.default_lang]
        return [str(x) for x in langs]

    def resolve_lang(self, lang: str | None = None) -> str:
        """把外部传入的 lang 归一化到本领域包支持的语言。"""
        candidate = (lang or "").strip().lower()
        if not candidate:
            return self.default_lang
        # 兼容 zh-CN / zh_CN / en-US
        base = candidate.replace("_", "-").split("-")[0]
        for supported in self.supported_langs:
            if base == supported.replace("_", "-").split("-")[0].lower():
                return supported
        return self.default_lang

    def _localized(self, key: str, lang: str | None = None) -> str:
        raw = self.data.get(key) or ""
        if isinstance(raw, str):
            return raw
        if not isinstance(raw, dict):
            return ""
        resolved = self.resolve_lang(lang)
        if resolved in raw:
            return str(raw[resolved])
        return str(raw.get(self.default_lang) or next(iter(raw.values()), ""))

    def display_name(self, lang: str | None = None) -> str:
        return self._localized("display_name", lang) or self.name

    def description(self, lang: str | None = None) -> str:
        return self._localized("description", lang)

    # ── 抽取 schema ────────────────────────────────────────────

    @property
    def schema(self) -> dict[str, dict[str, str]]:
        """分类 -> 字段 -> 字段说明。"""
        return self.data.get("schema") or {}

    @property
    def field_structure(self) -> dict[str, list[str]]:
        """分类 -> 字段名列表（供合并 / 收敛 / 幻觉过滤使用）。"""
        return {section: list(fields.keys()) for section, fields in self.schema.items()}

    # ── 预处理与对比参数 ──────────────────────────────────────

    @property
    def chunking(self) -> dict[str, Any]:
        return self.data.get("chunking") or {}

    def chunk_param(self, key: str, default: Any = None) -> Any:
        return self.chunking.get(key, default)

    @property
    def comparison_queries(self) -> list[str]:
        return [str(q) for q in (self.data.get("comparison_queries") or [])]

    def table_dimensions(self, lang: str | None = None) -> list[str]:
        raw = self.data.get("table_dimensions") or {}
        if not isinstance(raw, dict):
            return []
        resolved = self.resolve_lang(lang)
        dims = raw.get(resolved) or raw.get(self.default_lang)
        if dims is None and raw:
            dims = next(iter(raw.values()))
        return [str(d) for d in (dims or [])]

    # ── 反幻觉 ────────────────────────────────────────────────

    @property
    def hallucination_patterns(self) -> list[str]:
        return [str(p) for p in (self.data.get("hallucination_patterns") or [])]

    def not_mentioned(self, lang: str | None = None) -> str:
        """抽取结果中「未提及」的标准占位文案。"""
        raw = self.data.get("not_mentioned") or {}
        if isinstance(raw, str):
            return raw
        resolved = self.resolve_lang(lang)
        if resolved in raw:
            return str(raw[resolved])
        return str(raw.get(self.default_lang) or "未提及")

    def column_not_mentioned(self, lang: str | None = None) -> str:
        """对比表格单元格为空时的占位文案。

        与 :meth:`not_mentioned` 分开：抽取结果用「未提及」，
        表格单元格用更明确的「原文未提及」。未单独配置时回退到 ``not_mentioned``。
        """
        raw = self.data.get("column_not_mentioned") or {}
        if isinstance(raw, str):
            return raw
        resolved = self.resolve_lang(lang)
        if resolved in raw:
            return str(raw[resolved])
        return self.not_mentioned(lang)

    @property
    def min_english_terms(self) -> int:
        """值中出现多少个英文术语且全部未命中原文时才判定为幻觉（默认 3）。"""
        try:
            return int(self.data.get("min_english_terms", 3))
        except (TypeError, ValueError):
            return 3

    # ── Prompt ────────────────────────────────────────────────

    def prompt_path(self, kind: str, lang: str | None = None) -> Path | None:
        """返回某种 prompt 在指定语言下的文件路径（未找到返回 None）。"""
        prompts = self.data.get("prompts") or {}
        entry = prompts.get(kind)
        resolved = self.resolve_lang(lang)
        if isinstance(entry, str):
            candidate = self.root / entry
            return candidate if candidate.is_file() else None
        if not isinstance(entry, dict):
            return None
        for candidate_lang in (resolved, self.default_lang):
            rel = entry.get(candidate_lang)
            if rel:
                candidate = self.root / str(rel)
                if candidate.is_file():
                    return candidate
        return None

    def prompt_template(self, kind: str, lang: str | None = None) -> str:
        """读取原始模板文本（保留 ``{{PLACEHOLDER}}``）。"""
        if kind not in PROMPT_KINDS:
            raise DomainPackError(
                f"领域包 {self.name!r} 不支持 prompt 种类 {kind!r}，"
                f"可用: {', '.join(sorted(PROMPT_KINDS))}"
            )
        cache_key = f"{kind}:{self.resolve_lang(lang)}"
        if cache_key in self._prompt_cache:
            return self._prompt_cache[cache_key]

        path = self.prompt_path(kind, lang)
        if path is None:
            raise DomainPackError(
                f"领域包 {self.name!r} 缺少 {kind} prompt 文件"
                f"（已尝试语言: {self.resolve_lang(lang)} / {self.default_lang}）"
            )
        text = path.read_text(encoding="utf-8")
        self._prompt_cache[cache_key] = text
        return text

    def _render(self, kind: str, lang: str | None, **values: str) -> str:
        text = self.prompt_template(kind, lang)
        for placeholder, value in values.items():
            text = text.replace("{{" + placeholder.upper() + "}}", value)
        return text

    def extraction_prompt(
        self, lang: str | None = None, schema: dict | None = None
    ) -> str:
        """渲染结构化抽取 system prompt。

        Args:
            lang: 语言，默认领域包默认语言。
            schema: 自定义字段结构（分类 -> 字段 -> 说明）；为 None 时使用领域包自带 schema。
        """
        target = self.schema if schema is None else schema
        schema_json = json.dumps(target or {}, ensure_ascii=False, indent=4)
        return self._render("extraction", lang, schema=schema_json)

    def column_prompt(self, lang: str | None = None, dimensions: list[str] | None = None) -> str:
        """渲染单篇论文「对比表格一列」的 system prompt。"""
        dims = list(dimensions) if dimensions else self.table_dimensions(lang)
        dim_list = "\n".join(f"{i + 1}. {d}" for i, d in enumerate(dims))
        skeleton = "\n".join(f"### {d}\n<内容>" for d in dims)
        return self._render(
            "column", lang, dimensions=dim_list, column_skeleton=skeleton
        )

    def analysis_prompt(self, lang: str | None = None) -> str:
        return self.prompt_template("analysis", lang)

    def profile_prompt(self, lang: str | None = None) -> str:
        return self.prompt_template("profile", lang)

    # ── 评测用例 ──────────────────────────────────────────────

    def eval_cases(self) -> list[dict]:
        path = self.root / str(self.data.get("eval_cases") or "eval_cases.jsonl")
        if not path.is_file():
            return []
        cases = []
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise DomainPackError(
                    f"{path.name}:{lineno} 不是合法 JSON: {exc}"
                ) from exc
        return cases

    # ── 校验 ──────────────────────────────────────────────────

    def validate(self) -> list[str]:
        """校验领域包完整性，返回告警列表；致命问题直接抛 DomainPackError。"""
        warnings: list[str] = []

        if not self.schema:
            raise DomainPackError(f"领域包 {self.name!r}: schema.json 为空或缺少字段定义")
        for section, fields in self.schema.items():
            if not isinstance(fields, dict) or not fields:
                raise DomainPackError(
                    f"领域包 {self.name!r}: schema 分类 {section!r} 必须是 字段->说明 的非空对象"
                )

        if not self.comparison_queries:
            warnings.append("comparison_queries 为空，多篇对比将检索不到上下文")
        if not self.table_dimensions():
            raise DomainPackError(f"领域包 {self.name!r}: table_dimensions 为空")
        for lang in self.supported_langs:
            if not self.table_dimensions(lang):
                warnings.append(f"table_dimensions 缺少语言 {lang!r}")
        if not self.hallucination_patterns:
            warnings.append("hallucination_patterns 为空，反幻觉过滤将失效")

        for kind in PROMPT_KINDS:
            if self.prompt_path(kind) is None:
                raise DomainPackError(
                    f"领域包 {self.name!r}: 缺少必需 prompt {kind}.<lang>.md"
                )
            template = self.prompt_template(kind)
            if kind == "extraction" and PLACEHOLDER_SCHEMA not in template:
                raise DomainPackError(
                    f"领域包 {self.name!r}: extraction prompt 缺少 {PLACEHOLDER_SCHEMA} 占位符"
                )
            if kind == "column":
                for ph in (PLACEHOLDER_DIMENSIONS, PLACEHOLDER_COLUMN_SKELETON):
                    if ph not in template:
                        raise DomainPackError(
                            f"领域包 {self.name!r}: column prompt 缺少 {ph} 占位符"
                        )
            # 渲染后不应残留未替换占位符
            rendered = {
                "extraction": lambda: self.extraction_prompt(),
                "column": lambda: self.column_prompt(),
                "analysis": lambda: self.analysis_prompt(),
                "profile": lambda: self.profile_prompt(),
            }[kind]()
            leftover = re.findall(r"\{\{[A-Z_]+\}\}", rendered)
            if leftover:
                warnings.append(f"{kind} prompt 渲染后残留占位符: {leftover}")

        try:
            self.eval_cases()
        except DomainPackError:
            raise

        return warnings


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise DomainPackError(f"缺少文件: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DomainPackError(f"{path} 不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise DomainPackError(f"{path} 顶层必须是 JSON 对象")
    return data


@lru_cache(maxsize=32)
def load_domain(name: str) -> DomainPack:
    """按名称加载领域包（带缓存）。"""
    key = (name or "").strip()
    if not key:
        raise DomainPackError("领域包名称为空")
    if not _VALID_NAME.match(key):
        raise DomainPackError(
            f"非法领域包名称 {key!r}：只允许小写字母、数字、点、下划线和连字符，且以字母或数字开头"
        )

    root = DOMAINS_DIR / key
    if not root.is_dir():
        available = ", ".join(list_domains()) or "（无）"
        raise DomainPackError(f"领域包 {key!r} 不存在于 {DOMAINS_DIR}；可用: {available}")

    data = _read_json(root / "domain.json")
    schema = _read_json(root / "schema.json")

    # domain.json 里的 schema 字段允许省略，统一以 schema.json 为准
    data = {**data, "schema": schema}
    data.setdefault("name", key)

    pack = DomainPack(name=key, root=root, data=data)
    pack.validate()
    logger.debug("Loaded domain pack %s v%s from %s", key, pack.version, root)
    return pack


def list_domains() -> list[str]:
    """列出 ``domains/`` 下所有含 domain.json 的领域包。"""
    if not DOMAINS_DIR.is_dir():
        return []
    return sorted(
        child.name
        for child in DOMAINS_DIR.iterdir()
        if child.is_dir() and (child / "domain.json").is_file()
    )


def active_domain_name() -> str:
    """当前激活的领域包名称（环境变量 ``DOMAIN_PACK``，默认 ai-papers）。"""
    return (os.getenv(ENV_VAR) or DEFAULT_DOMAIN).strip() or DEFAULT_DOMAIN


def get_domain(name: str | None = None) -> DomainPack:
    """获取领域包；``name`` 为空时读取环境变量 ``DOMAIN_PACK``。"""
    return load_domain(name or active_domain_name())


def reset_cache() -> None:
    """清空加载缓存（测试用）。"""
    load_domain.cache_clear()


__all__ = [
    "DOMAINS_DIR",
    "DEFAULT_DOMAIN",
    "ENV_VAR",
    "DomainPack",
    "DomainPackError",
    "PLACEHOLDER_SCHEMA",
    "PLACEHOLDER_DIMENSIONS",
    "PLACEHOLDER_COLUMN_SKELETON",
    "PROMPT_KINDS",
    "active_domain_name",
    "get_domain",
    "list_domains",
    "load_domain",
    "reset_cache",
]
