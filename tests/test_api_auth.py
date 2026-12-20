# -*- coding: utf-8 -*-
"""认证 API 路由测试"""
import os
import asyncio
import sqlite3
import pytest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend.routes.auth import register, RegisterRequest

os.environ["SKIP_CONFIG_VALIDATION"] = "1"


class TestRegister:
    """用户注册测试"""

    @patch("backend.routes.auth.verify_code")
    @patch("backend.routes.auth.consume_verification")
    @patch("backend.routes.auth.send_verification_code")
    def test_register_success(self, mock_send, mock_consume, mock_verify, client):
        mock_verify.return_value = True
        mock_consume.return_value = True

        response = client.post("/api/auth/register", json={
            "username": "newuser",
            "email": "new@test.com",
            "password": "TestPass123!",
            "verification_code": "123456",
            "display_name": "New User",
        })
        assert response.status_code == 200
        data = response.json()
        assert "user" in data
        assert "access_token" in data
        assert "refresh_token" in data

    @patch("backend.routes.auth.verify_code")
    @patch("backend.routes.auth.consume_verification")
    def test_register_duplicate_username(self, mock_consume, mock_verify, client):
        mock_verify.return_value = True
        mock_consume.return_value = True

        client.post("/api/auth/register", json={
            "username": "dupeuser",
            "email": "dupe1@test.com",
            "password": "TestPass123!",
            "verification_code": "123456",
        })
        response = client.post("/api/auth/register", json={
            "username": "dupeuser",
            "email": "dupe2@test.com",
            "password": "TestPass123!",
            "verification_code": "123456",
        })
        assert response.status_code == 409

    @patch("backend.routes.auth.verify_code")
    @patch("backend.routes.auth.consume_verification")
    def test_register_race_duplicate_username_returns_409(self, mock_consume, mock_verify):
        """并发竞态：预检查通过但插入时撞唯一约束，应返回 409 而非 500"""
        mock_verify.return_value = True
        mock_consume.return_value = True

        # 模拟并发竞态：预检查查不到用户名，插入时撞唯一约束（create_user 抛 IntegrityError）
        with patch("backend.routes.auth.db.get_user_by_username", return_value=None), \
             patch("backend.routes.auth.db.get_user_by_email", return_value=None), \
             patch("backend.routes.auth.db.create_user", side_effect=sqlite3.IntegrityError):
            req = RegisterRequest(
                username="raceuser",
                email="race2@test.com",
                password="TestPass123!",
                verification_code="123456",
            )
            request = SimpleNamespace(query_params={}, headers={})
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(register.__wrapped__(request, req))
        assert exc_info.value.status_code == 409

    def test_register_invalid_username(self, client):
        response = client.post("/api/auth/register", json={
            "username": "bad user!",
            "email": "test@test.com",
            "password": "TestPass123!",
            "verification_code": "123456",
        })
        assert response.status_code == 422

    def test_register_short_password(self, client):
        response = client.post("/api/auth/register", json={
            "username": "user1",
            "email": "test@test.com",
            "password": "12345",
            "verification_code": "123456",
        })
        assert response.status_code == 422

    def test_register_invalid_email(self, client):
        response = client.post("/api/auth/register", json={
            "username": "user1",
            "email": "not-an-email",
            "password": "TestPass123!",
            "verification_code": "123456",
        })
        assert response.status_code == 400

    def test_register_wrong_verification_code(self, client):
        with patch("backend.routes.auth.verify_code", return_value=False):
            response = client.post("/api/auth/register", json={
                "username": "user1",
                "email": "test@test.com",
                "password": "TestPass123!",
                "verification_code": "000000",
            })
            assert response.status_code == 400


class TestLogin:
    """用户登录测试"""

    def test_login_success(self, auth_client, populated_db):
        response = auth_client.post("/api/auth/login", json={
            "username": "testuser",
            "password": "TestPass123!",
        })
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["user"]["username"] == "testuser"

    def test_login_wrong_password(self, auth_client, populated_db):
        response = auth_client.post("/api/auth/login", json={
            "username": "testuser",
            "password": "WrongPass!",
        })
        assert response.status_code == 401

    def test_login_nonexistent_user(self, client):
        response = client.post("/api/auth/login", json={
            "username": "ghost",
            "password": "Whatever123!",
        })
        assert response.status_code == 401


class TestRefreshToken:
    """刷新令牌测试"""

    def test_refresh_success(self, auth_client, user_tokens):
        """使用预生成的刷新令牌测试刷新功能"""
        refresh_token = user_tokens["refresh_token"]
        response = auth_client.post("/api/auth/refresh", json={
            "refresh_token": refresh_token,
        })
        assert response.status_code == 200
        assert "access_token" in response.json()

    def test_refresh_invalid_token(self, client):
        response = client.post("/api/auth/refresh", json={
            "refresh_token": "invalid-token",
        })
        assert response.status_code == 401


class TestProfile:
    """个人资料测试"""

    def test_get_profile(self, auth_client):
        response = auth_client.get("/api/auth/me")
        assert response.status_code == 200
        assert "user" in response.json()

    def test_update_profile(self, auth_client):
        response = auth_client.put("/api/auth/me", json={
            "display_name": "Updated Name",
        })
        assert response.status_code == 200
        assert response.json()["user"]["display_name"] == "Updated Name"

    def test_profile_unauthorized(self, client):
        response = client.get("/api/auth/me")
        assert response.status_code == 401

    def test_profile_expired_token(self, client, expired_token):
        response = client.get("/api/auth/me", headers={
            "Authorization": f"Bearer {expired_token}",
        })
        assert response.status_code == 401


class TestChangePassword:
    """修改密码测试"""

    def test_change_password_success(self, auth_client):
        response = auth_client.post("/api/auth/change-password", json={
            "old_password": "TestPass123!",
            "new_password": "NewPass456!",
        })
        assert response.status_code == 200

    def test_change_password_wrong_old(self, auth_client):
        response = auth_client.post("/api/auth/change-password", json={
            "old_password": "WrongOldPass!",
            "new_password": "NewPass456!",
        })
        assert response.status_code == 400

    def test_change_password_bilingual_en(self, auth_client):
        response = auth_client.post("/api/auth/change-password", json={
            "old_password": "TestPass123!",
            "new_password": "NewPass456!",
        }, headers={"Accept-Language": "en"})
        assert response.status_code == 200
        assert response.json()["message"] == "Password changed successfully"

    def test_change_password_bilingual_zh_default(self, auth_client):
        response = auth_client.post("/api/auth/change-password", json={
            "old_password": "TestPass123!",
            "new_password": "NewPass456!",
        })
        assert response.status_code == 200
        assert response.json()["message"] == "密码修改成功"


class TestSendCode:
    """发送验证码测试"""

    @patch("backend.routes.auth.send_verification_code")
    def test_send_code_success(self, mock_send, client):
        mock_send.return_value = {"success": True, "message": "验证码已发送"}
        response = client.post("/api/auth/send-code", json={
            "email": "test@example.com",
        })
        assert response.status_code == 200

    @patch("backend.routes.auth.send_verification_code")
    def test_send_code_rate_limited(self, mock_send, client):
        mock_send.return_value = {"success": False, "message": "发送过于频繁"}
        response = client.post("/api/auth/send-code", json={
            "email": "test@example.com",
        })
        assert response.status_code == 429

    def test_send_code_invalid_email(self, client):
        response = client.post("/api/auth/send-code", json={
            "email": "not-an-email",
        })
        assert response.status_code == 400


class TestForgotPassword:
    """忘记密码 / 重置密码测试"""

    @patch("backend.routes.auth.send_verification_code")
    def test_forgot_send_code_success(self, mock_send, client, populated_db):
        mock_send.return_value = {"success": True, "message": "验证码已发送"}
        response = client.post("/api/auth/forgot-password/send-code", json={
            "email": "test@example.com",
        })
        assert response.status_code == 200
        mock_send.assert_called_once_with("test@example.com")

    @patch("backend.routes.auth.send_verification_code")
    def test_forgot_send_code_unknown_email(self, mock_send, client):
        mock_send.return_value = {"success": True, "message": "验证码已发送"}
        response = client.post("/api/auth/forgot-password/send-code", json={
            "email": "ghost@example.com",
        })
        assert response.status_code == 400
        mock_send.assert_not_called()

    def test_forgot_send_code_invalid_email(self, client):
        response = client.post("/api/auth/forgot-password/send-code", json={
            "email": "not-an-email",
        })
        assert response.status_code == 400

    @patch("backend.routes.auth.send_verification_code")
    def test_forgot_send_code_rate_limited(self, mock_send, client, populated_db):
        mock_send.return_value = {"success": False, "message": "发送过于频繁"}
        response = client.post("/api/auth/forgot-password/send-code", json={
            "email": "test@example.com",
        })
        assert response.status_code == 429

    @patch("backend.routes.auth.verify_code")
    @patch("backend.routes.auth.consume_verification")
    def test_forgot_reset_success(self, mock_consume, mock_verify, auth_client, populated_db):
        mock_verify.return_value = True
        mock_consume.return_value = True
        response = auth_client.post("/api/auth/forgot-password/reset", json={
            "email": "test@example.com",
            "verification_code": "123456",
            "new_password": "NewPass456!",
        })
        assert response.status_code == 200
        assert response.json()["message"] == "密码重置成功"
        # 使用新密码可以登录
        login = auth_client.post("/api/auth/login", json={
            "username": "testuser",
            "password": "NewPass456!",
        })
        assert login.status_code == 200

    @patch("backend.routes.auth.verify_code")
    @patch("backend.routes.auth.consume_verification")
    def test_forgot_reset_bilingual_en(self, mock_consume, mock_verify, auth_client, populated_db):
        mock_verify.return_value = True
        mock_consume.return_value = True
        response = auth_client.post("/api/auth/forgot-password/reset", json={
            "email": "test@example.com",
            "verification_code": "123456",
            "new_password": "NewPass456!",
        }, headers={"Accept-Language": "en"})
        assert response.status_code == 200
        assert response.json()["message"] == "Password reset successfully"

    def test_forgot_reset_wrong_code(self, auth_client, populated_db):
        with patch("backend.routes.auth.verify_code", return_value=False):
            response = auth_client.post("/api/auth/forgot-password/reset", json={
                "email": "test@example.com",
                "verification_code": "000000",
                "new_password": "NewPass456!",
            })
        assert response.status_code == 400

    def test_forgot_reset_weak_password(self, auth_client, populated_db):
        response = auth_client.post("/api/auth/forgot-password/reset", json={
            "email": "test@example.com",
            "verification_code": "123456",
            "new_password": "12345678",
        })
        assert response.status_code == 400

    def test_forgot_reset_short_password(self, auth_client, populated_db):
        response = auth_client.post("/api/auth/forgot-password/reset", json={
            "email": "test@example.com",
            "verification_code": "123456",
            "new_password": "12345",
        })
        assert response.status_code == 422

    def test_forgot_reset_unknown_email(self, client):
        with patch("backend.routes.auth.verify_code", return_value=True), \
             patch("backend.routes.auth.consume_verification", return_value=True):
            response = client.post("/api/auth/forgot-password/reset", json={
                "email": "ghost@example.com",
                "verification_code": "123456",
                "new_password": "NewPass456!",
            })
        assert response.status_code == 400


class TestUsage:
    """用量查询测试"""

    def test_get_usage(self, auth_client):
        response = auth_client.get("/api/auth/usage")
        assert response.status_code == 200
        usage = response.json()["usage"]
        assert usage["papers_per_chat"]["limit"] == 3

    def test_get_usage_contains_all_limits(self, auth_client):
        response = auth_client.get("/api/auth/usage")
        assert response.status_code == 200
        data = response.json()
        assert "all_limits" in data
        assert data["plan"] == "free"
        assert data["all_limits"]["free"]["papers"] == 5
        assert data["all_limits"]["pro"]["chat_messages_per_day"] == 30


class TestUpgradeRequest:
    """升级申请 API 测试"""

    def test_submit_upgrade_request(self, auth_client):
        response = auth_client.post("/api/auth/upgrade-request", json={"plan": "pro"})
        assert response.status_code == 200
        data = response.json()["request"]
        assert data["requested_plan"] == "pro"
        assert data["status"] == "pending"

    def test_submit_duplicate_pending(self, auth_client):
        auth_client.post("/api/auth/upgrade-request", json={"plan": "pro"})
        response = auth_client.post("/api/auth/upgrade-request", json={"plan": "enterprise"})
        assert response.status_code == 200
        data = response.json()["request"]
        assert data["requested_plan"] == "pro"
        assert data["status"] == "pending"

    def test_submit_invalid_plan(self, auth_client):
        response = auth_client.post("/api/auth/upgrade-request", json={"plan": "gold"})
        assert response.status_code == 422

    def test_get_upgrade_request(self, auth_client):
        response = auth_client.get("/api/auth/upgrade-request")
        assert response.status_code == 200
        assert response.json()["request"] is None
        auth_client.post("/api/auth/upgrade-request", json={"plan": "pro"})
        response = auth_client.get("/api/auth/upgrade-request")
        assert response.json()["request"]["status"] == "pending"

    def test_upgrade_request_unauthorized(self, client):
        response = client.post("/api/auth/upgrade-request", json={"plan": "pro"})
        assert response.status_code == 401

class TestDeleteAccount:
    """自助注销账号 API 测试"""

    def test_delete_account_requires_auth(self, client):
        response = client.post("/api/auth/delete-account", json={"password": "TestPass123!"})
        assert response.status_code == 401

    def test_delete_account_wrong_password(self, auth_client):
        response = auth_client.post("/api/auth/delete-account", json={"password": "WrongPass!"})
        assert response.status_code == 400

    @patch("src.services.vector_store.delete_paper_from_vector")
    def test_delete_account_success(self, mock_vector, auth_client, populated_db):
        mock_vector.return_value = True
        response = auth_client.post("/api/auth/delete-account", json={"password": "TestPass123!"})
        assert response.status_code == 200
        db = populated_db["db"]
        assert db.get_user_by_id(populated_db["user_id"]) is None
        me = auth_client.get("/api/auth/me")
        assert me.status_code == 401
