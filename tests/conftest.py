# -*- coding: utf-8 -*-
"""pytest 共享 fixtures - 增强版"""
import os
import sys
import json
import time
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta, timezone

# 跳过配置校验（测试环境无真实 API Key）
os.environ["SKIP_CONFIG_VALIDATION"] = "1"
# 内网管理端鉴权键（测试用）
os.environ["ADMIN_API_KEY"] = "test-admin-key"
# 在线支付：测试环境默认开启——大量既有用例靠 create-order 造付费状态。
# 验证「支付关闭」行为的用例（test_payment_manual.py）直接 monkeypatch
# config.PAYMENT_ENABLED，不依赖这个环境变量。
os.environ["PAYMENT_ENABLED"] = "1"
# 对比结果集合级缓存：测试环境默认关闭，避免跨用例污染；专项测试单独开启
# 对比缓存总开关：测试环境保持开启，由各子开关单独控制
os.environ["COMPARISON_CACHE_ENABLED"] = "1"
os.environ["COMPARISON_RESULT_CACHE_ENABLED"] = "0"
# 论文档案缓存：测试环境默认关闭，专项测试单独开启
os.environ["PAPER_PROFILE_ENABLED"] = "0"
# 论文级检索片段缓存 / 论文列缓存：测试环境默认关闭，专项测试单独开启
os.environ["PAPER_RETRIEVAL_CACHE_ENABLED"] = "0"
os.environ["PAPER_COLUMN_CACHE_ENABLED"] = "0"

# 确保项目根目录在 Python 路径中
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

# 为缺失的三方依赖安装空壳（已安装时是 no-op），
# 让纯逻辑测试在未装 langgraph / openai / chromadb 的裸环境里也能收集运行。
from tests._dependency_stubs import install_stubs  # noqa: E402

install_stubs()

# ── 生产库隔离 ────────────────────────────────────────────────
# data_flow_monitor / llm_cache 等模块按 database.DB_PATH 落库。
# 未使用 temp_db fixture 的用例（如 test_email_service）会把监控事件
# 直接写进生产库，污染真实运营数据（曾导致 data_flow_events 里出现
# "邮件发送失败: boom" 这类测试 fixture 字面量，让监控报表失真）。
# 这里在**收集阶段**就把默认库指向会话级临时文件，生产库永不被测试触碰。
import tempfile  # noqa: E402

from src.services import database as _database  # noqa: E402

_SESSION_DB_DIR = Path(tempfile.mkdtemp(prefix="litlens-test-db-"))
_database.DB_PATH = _SESSION_DB_DIR / "session.db"


# ────────────────────────────────────────────────────────────────
# 数据库 Fixtures
# ────────────────────────────────────────────────────────────────

@pytest.fixture
def temp_db(tmp_path):
    """临时数据库 fixture - 隔离真实数据库"""
    from src.services import database
    original_path = database.DB_PATH
    database.DB_PATH = tmp_path / "test.db"
    database.init_db()
    yield database
    database.DB_PATH = original_path


@pytest.fixture
def populated_db(temp_db):
    """预填充用户和论文的数据库 fixture"""
    user_id = "test-user-001"
    temp_db.create_user(
        user_id=user_id,
        username="testuser",
        email="test@example.com",
        password_hash="fakehash",
        display_name="Test User",
    )
    paper_id = "test-paper-001"
    temp_db.add_paper(
        paper_id=paper_id,
        user_id=user_id,
        title="Test Paper on Transformers",
        filename="transformers.pdf",
        filepath="/tmp/transformers.pdf",
        authors="Vaswani et al.",
        file_size=1024000,
    )
    return {"db": temp_db, "user_id": user_id, "paper_id": paper_id}


# ────────────────────────────────────────────────────────────────
# 认证 Fixtures
# ────────────────────────────────────────────────────────────────

@pytest.fixture
def user_tokens():
    """生成有效的访问令牌和刷新令牌"""
    from src.services.auth import create_access_token, create_refresh_token
    user_id = "test-user-001"
    access_token = create_access_token(user_id)
    refresh_token = create_refresh_token(user_id)
    return {
        "user_id": user_id,
        "access_token": access_token,
        "refresh_token": refresh_token,
    }


@pytest.fixture
def auth_headers(user_tokens):
    """带认证头的请求头字典"""
    return {"Authorization": f"Bearer {user_tokens['access_token']}"}


@pytest.fixture
def expired_token():
    """已过期的令牌"""
    import jwt
    payload = {
        "sub": "expired-user",
        "type": "access",
        "iat": datetime.now(timezone.utc) - timedelta(days=2),
        "exp": datetime.now(timezone.utc) - timedelta(days=1),
    }
    return jwt.encode(payload, os.getenv("JWT_SECRET_KEY", "change-me-in-production-use-openssl-rand-hex-32"), algorithm="HS256")


# ────────────────────────────────────────────────────────────────
# FastAPI 客户端 Fixtures
# ────────────────────────────────────────────────────────────────

@pytest.fixture
def client(temp_db):
    """FastAPI 测试客户端（使用临时数据库）"""
    from fastapi.testclient import TestClient
    from backend.main import app
    return TestClient(app)


@pytest.fixture
def auth_client(client, populated_db):
    """已认证的 FastAPI 客户端"""
    from src.services.auth import create_access_token, hash_password
    db = populated_db["db"]
    user_id = populated_db["user_id"]

    # 重新设置密码哈希为真实可验证的哈希
    real_hash = hash_password("TestPass123!")
    db.update_user_password(user_id, real_hash)

    token = create_access_token(user_id)
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def admin_client(auth_client, populated_db):
    """内网管理端客户端（携带 X-Admin-Key，不依赖用户表）"""
    auth_client.headers["X-Admin-Key"] = "test-admin-key"
    return auth_client


# ────────────────────────────────────────────────────────────────
# 数据 Fixtures
# ────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_paper_id():
    """示例论文 ID"""
    return "test-paper-001"


@pytest.fixture
def sample_extraction():
    """示例抽取结果"""
    return {
        "基础信息": {
            "title": "Test Paper",
            "authors": "Test Author",
            "year": "2024",
            "task_direction": "NLP",
        },
        "核心技术": {
            "model_architecture": "Transformer",
            "algorithm_idea": "Attention mechanism",
            "improvement": "Multi-head attention",
        },
        "实验配置": {
            "datasets": "GLUE, SuperGLUE",
            "experiment_env": "PyTorch, A100 GPU",
            "metrics": "Accuracy, F1",
        },
        "对比基准": {
            "baselines": "BERT, RoBERTa",
            "comparison_models": "GPT-4, Claude",
            "ablation_conclusion": "Multi-head attention is crucial",
        },
        "论文短板": {
            "limitations": "Computational cost",
            "unsolved_problems": "Long sequence handling",
            "optimization_direction": "Efficient attention",
        },
    }


@pytest.fixture
def sample_extraction_2():
    """第二篇论文的示例抽取结果"""
    return {
        "基础信息": {
            "title": "Another Paper",
            "authors": "Another Author",
            "year": "2025",
            "task_direction": "CV",
        },
        "核心技术": {
            "model_architecture": "ViT",
            "algorithm_idea": "Vision Transformer",
            "improvement": "Patch embedding",
        },
        "实验配置": {
            "datasets": "ImageNet, CIFAR-100",
            "experiment_env": "PyTorch, V100 GPU",
            "metrics": "Top-1 Accuracy, Top-5 Accuracy",
        },
        "对比基准": {
            "baselines": "ResNet-50, EfficientNet",
            "comparison_models": "DeiT, Swin Transformer",
            "ablation_conclusion": "Patch size matters",
        },
        "论文短板": {
            "limitations": "Data hungry",
            "unsolved_problems": "Small dataset generalization",
            "optimization_direction": "Data augmentation",
        },
    }


@pytest.fixture
def fake_pdf_bytes():
    """生成最小有效 PDF 文件内容"""
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n4 0 obj\n<< /Length 44 >>\nstream\nBT\n/F1 12 Tf\n100 700 Td\n(Hello World) Tj\nET\nendstream\nendobj\n5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\nxref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n0000000266 00000 n \n0000000360 00000 n \ntrailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n434\n%%EOF"
