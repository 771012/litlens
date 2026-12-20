# -*- coding: utf-8 -*-
"""API 速率限制"""
from slowapi import Limiter
from slowapi.util import get_remote_address

# 创建限流器
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["100/minute"],  # 默认每分钟 100 次
)

# 关键 API 限流策略
UPLOAD_LIMIT = "10/minute"        # 上传: 每分钟 10 次
EXTRACTION_LIMIT = "5/minute"     # 抽取: 每分钟 5 次
COMPARISON_LIMIT = "3/minute"     # 对比: 每分钟 3 次
CHAT_LIMIT = "20/minute"          # 对话: 每分钟 20 次
