# -*- coding: utf-8 -*-
"""认证服务测试 - JWT + 密码哈希"""
import os
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services.auth import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_user_id,
    SECRET_KEY,
    ALGORITHM,
)


class TestPasswordHashing:
    """密码哈希测试"""

    def test_hash_password_returns_string(self):
        hashed = hash_password("mypassword")
        assert isinstance(hashed, str)

    def test_hash_password_not_plaintext(self):
        hashed = hash_password("mypassword")
        assert "mypassword" not in hashed

    def test_verify_correct_password(self):
        hashed = hash_password("TestPass123!")
        assert verify_password("TestPass123!", hashed) is True

    def test_verify_wrong_password(self):
        hashed = hash_password("TestPass123!")
        assert verify_password("WrongPass456!", hashed) is False

    def test_different_hashes_for_same_password(self):
        h1 = hash_password("samepassword")
        h2 = hash_password("samepassword")
        assert h1 != h2

    def test_empty_password(self):
        hashed = hash_password("")
        assert verify_password("", hashed) is True

    def test_unicode_password(self):
        pwd = "密码测试🔐"
        hashed = hash_password(pwd)
        assert verify_password(pwd, hashed) is True

    def test_long_password(self):
        pwd = "A" * 72  # bcrypt 72-byte limit
        hashed = hash_password(pwd)
        assert verify_password(pwd, hashed) is True


class TestJWT:
    """JWT 令牌测试"""

    def test_create_access_token_returns_string(self):
        token = create_access_token("user-123")
        assert isinstance(token, str)
        assert len(token) > 20

    def test_decode_access_token(self):
        token = create_access_token("user-123")
        payload = decode_token(token)
        assert payload is not None
        assert payload["sub"] == "user-123"
        assert payload["type"] == "access"

    def test_create_refresh_token(self):
        token = create_refresh_token("user-123")
        payload = decode_token(token)
        assert payload is not None
        assert payload["sub"] == "user-123"
        assert payload["type"] == "refresh"

    def test_access_token_has_expiry(self):
        token = create_access_token("user-123")
        payload = decode_token(token)
        assert "exp" in payload

    def test_access_token_expiry_span_unchanged_by_timezone_handling(self):
        from src.services.auth import ACCESS_TOKEN_EXPIRE_MINUTES

        token = create_access_token("user-123")
        payload = decode_token(token)
        assert payload["exp"] - payload["iat"] == ACCESS_TOKEN_EXPIRE_MINUTES * 60

    def test_refresh_token_has_expiry(self):
        token = create_refresh_token("user-123")
        payload = decode_token(token)
        assert "exp" in payload

    def test_decode_expired_token(self):
        import jwt
        payload = {
            "sub": "user-123",
            "type": "access",
            "iat": datetime.now(timezone.utc) - timedelta(days=2),
            "exp": datetime.now(timezone.utc) - timedelta(days=1),
        }
        token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
        result = decode_token(token)
        assert result is None

    def test_decode_invalid_token(self):
        result = decode_token("not-a-valid-jwt")
        assert result is None

    def test_decode_empty_token(self):
        result = decode_token("")
        assert result is None

    def test_decode_tampered_token(self):
        token = create_access_token("user-123")
        tampered = token[:-5] + "XXXXX"
        result = decode_token(tampered)
        assert result is None

    def test_access_token_extra_payload(self):
        token = create_access_token("user-123", extra={"role": "admin"})
        payload = decode_token(token)
        assert payload["role"] == "admin"

    def test_different_users_different_tokens(self):
        t1 = create_access_token("user-1")
        t2 = create_access_token("user-2")
        assert t1 != t2


class TestGenerateUserId:
    """用户 ID 生成测试"""

    def test_returns_string(self):
        uid = generate_user_id()
        assert isinstance(uid, str)

    def test_unique_ids(self):
        ids = {generate_user_id() for _ in range(100)}
        assert len(ids) == 100

    def test_uuid_format(self):
        uid = generate_user_id()
        parts = uid.split("-")
        assert len(parts) == 5
