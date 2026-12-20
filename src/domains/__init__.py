# -*- coding: utf-8 -*-
"""领域包（Domain Pack）子系统。

把「换个垂直领域」从改代码降级为加目录：抽取 schema、反幻觉规则、
对比维度、全部 prompt 都由 ``domains/<name>/`` 下的数据文件描述，
Python 侧只保留加载与渲染逻辑。

对外入口：

    from src.domains import get_domain

    domain = get_domain()                 # 读环境变量 DOMAIN_PACK
    domain = get_domain("legal-cases")    # 或显式指定

    domain.field_structure                # {分类: [字段, ...]}
    domain.extraction_prompt()            # 渲染好的 system prompt
    domain.table_dimensions("zh")         # 对比表格维度
"""
from src.domains.pack import (
    DEFAULT_DOMAIN,
    DOMAINS_DIR,
    ENV_VAR,
    PROMPT_KINDS,
    DomainPack,
    DomainPackError,
    active_domain_name,
    get_domain,
    list_domains,
    load_domain,
    reset_cache,
)

__all__ = [
    "DEFAULT_DOMAIN",
    "DOMAINS_DIR",
    "ENV_VAR",
    "PROMPT_KINDS",
    "DomainPack",
    "DomainPackError",
    "active_domain_name",
    "get_domain",
    "list_domains",
    "load_domain",
    "reset_cache",
]
