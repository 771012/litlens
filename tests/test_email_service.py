# -*- coding: utf-8 -*-
"""邮件验证码服务测试"""
import os
import time
import pytest
from unittest.mock import patch, MagicMock

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services import email_service


@pytest.fixture(autouse=True)
def clear_email_store():
    """每个测试前清空内存存储"""
    email_service._code_store.clear()
    email_service._send_history.clear()
    yield
    email_service._code_store.clear()
    email_service._send_history.clear()


class TestGenerateCode:
    """验证码生成测试"""

    def test_code_length(self):
        code = email_service.generate_code()
        assert len(code) == email_service.CODE_LENGTH

    def test_code_is_digits(self):
        code = email_service.generate_code()
        assert code.isdigit()

    def test_code_randomness(self):
        codes = {email_service.generate_code() for _ in range(50)}
        assert len(codes) > 1


class TestRateLimit:
    """频率限制测试"""

    def test_first_send_allowed(self):
        result = email_service.check_rate_limit("test@example.com")
        assert result is None

    def test_cooldown_blocks_rapid_send(self):
        email_service._record_send("test@example.com", "123456")
        result = email_service.check_rate_limit("test@example.com")
        assert result is not None
        assert "过于频繁" in result or "稍后" in result

    def test_max_per_hour_limit(self):
        email = "frequent@example.com"
        for i in range(email_service.CODE_MAX_PER_HOUR):
            email_service._send_history.setdefault(email, []).append(
                time.time() - 3600 + i * 10
            )
        email_service._send_history[email].append(time.time() - 10)
        result = email_service.check_rate_limit(email)
        assert result is not None

    def test_cleanup_expired(self):
        email = "old@example.com"
        email_service._send_history[email] = [time.time() - 7200]
        email_service._cleanup_expired(email)
        assert email not in email_service._send_history


class TestSendVerificationCode:
    """发送验证码测试"""

    @patch("src.services.email_service._send_via_luckycola")
    def test_send_success(self, mock_send):
        mock_send.return_value = {"success": True}
        result = email_service.send_verification_code("user@test.com")
        assert result["success"] is True
        assert "已发送" in result["message"] or "开发模式" in result["message"]

    @patch("src.services.email_service._send_via_luckycola")
    def test_send_stores_code(self, mock_send):
        mock_send.return_value = {"success": True}
        email_service.send_verification_code("user@test.com")
        assert "user@test.com" in email_service._code_store

    def test_send_rate_limited(self):
        email = "user@test.com"
        email_service._send_history.setdefault(email, []).append(time.time())
        result = email_service.send_verification_code(email)
        assert result["success"] is False


class TestVerifyCode:
    """验证码校验测试"""

    def test_verify_correct_code(self):
        email_service._code_store["user@test.com"] = {
            "code": "123456",
            "created_at": time.time(),
            "verified": False,
        }
        assert email_service.verify_code("user@test.com", "123456") is True

    def test_verify_wrong_code(self):
        email_service._code_store["user@test.com"] = {
            "code": "123456",
            "created_at": time.time(),
            "verified": False,
        }
        assert email_service.verify_code("user@test.com", "999999") is False

    def test_verify_expired_code(self):
        email_service._code_store["user@test.com"] = {
            "code": "123456",
            "created_at": time.time() - 600,
            "verified": False,
        }
        assert email_service.verify_code("user@test.com", "123456") is False

    def test_verify_nonexistent_email(self):
        assert email_service.verify_code("no@email.com", "123456") is False


class TestConsumeVerification:
    """验证码消费测试"""

    def test_consume_verified(self):
        email_service._code_store["user@test.com"] = {
            "code": "123456",
            "created_at": time.time(),
            "verified": True,
        }
        assert email_service.consume_verification("user@test.com") is True
        assert "user@test.com" not in email_service._code_store

    def test_consume_unverified(self):
        email_service._code_store["user@test.com"] = {
            "code": "123456",
            "created_at": time.time(),
            "verified": False,
        }
        assert email_service.consume_verification("user@test.com") is False

    def test_consume_nonexistent(self):
        assert email_service.consume_verification("no@email.com") is False


class TestSendFeedbackEmail:
    """反馈邮件测试"""

    def test_feedback_without_smtp_config(self):
        with patch.object(email_service, "LUCKYCOLA_SMTP_EMAIL", ""):
            result = email_service.send_feedback_email("bug", "Found a bug", "user@test.com")
            assert result["success"] is True

    @patch("urllib.request.urlopen")
    def test_feedback_with_smtp(self, mock_urlopen):
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"code": 200}'
        mock_urlopen.return_value.__enter__ = MagicMock(return_value=mock_response)
        mock_urlopen.return_value.__exit__ = MagicMock(return_value=False)
        with patch.object(email_service, "LUCKYCOLA_SMTP_EMAIL", "admin@test.com"):
            with patch.object(email_service, "LUCKYCOLA_APP_KEY", "test-key"):
                result = email_service.send_feedback_email("feature", "Great idea!", "user@test.com")
                assert result["success"] is True


class TestEscapeHtml:
    """HTML 转义测试"""

    def test_escape_angle_brackets(self):
        assert email_service._escape_html("<script>") == "&lt;script&gt;"

    def test_escape_ampersand(self):
        assert email_service._escape_html("a & b") == "a &amp; b"

    def test_escape_quotes(self):
        assert '&quot;' in email_service._escape_html('say "hello"')

class TestAgentSendProvider:
    """AgentSend 通道测试"""

    @pytest.fixture(autouse=True)
    def clean_agentsend_cache(self):
        email_service._agentsend_inbox.clear()
        yield
        email_service._agentsend_inbox.clear()

    @staticmethod
    def _fake_response(body: bytes, status: int):
        mock_response = MagicMock()
        mock_response.read.return_value = body
        mock_response.status = status
        cm = MagicMock()
        cm.__enter__.return_value = mock_response
        cm.__exit__.return_value = False
        return cm

    def test_ensure_inbox_with_configured_id(self):
        with patch.object(email_service, "AGENTSEND_INBOX_ID", "ibx_test"):
            result = email_service._ensure_agentsend_inbox()
        assert result["success"] is True
        assert result["id"] == "ibx_test"

    @patch("urllib.request.urlopen")
    def test_ensure_inbox_auto_create(self, mock_urlopen):
        mock_urlopen.side_effect = [
            self._fake_response(b'{"id": "ibx_new", "address": "a1@agentsend.io"}', 201)
        ]
        with patch.object(email_service, "AGENTSEND_INBOX_ID", ""), \
             patch.object(email_service, "AGENTSEND_API_KEY", "key"):
            result = email_service._ensure_agentsend_inbox()
        assert result["success"] is True
        assert result["id"] == "ibx_new"
        assert email_service._agentsend_inbox["id"] == "ibx_new"

    @patch("urllib.request.urlopen")
    def test_send_code_via_agentsend(self, mock_urlopen):
        mock_urlopen.side_effect = [
            self._fake_response(b'{"id": "msg_1", "status": "queued"}', 202)
        ]
        with patch.object(email_service, "AGENTSEND_INBOX_ID", "ibx_test"), \
             patch.object(email_service, "AGENTSEND_API_KEY", "key"), \
             patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "EMAIL_FALLBACK_PROVIDER", "none"):
            result = email_service.send_verification_code("user@test.com")
        assert result["success"] is True
        assert "已发送" in result["message"]

    @patch("urllib.request.urlopen")
    def test_agentsend_auto_create_then_send(self, mock_urlopen):
        mock_urlopen.side_effect = [
            self._fake_response(b'{"id": "ibx_new", "address": "a1@agentsend.io"}', 201),
            self._fake_response(b'{"id": "msg_1"}', 202),
        ]
        with patch.object(email_service, "AGENTSEND_INBOX_ID", ""), \
             patch.object(email_service, "AGENTSEND_API_KEY", "key"), \
             patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "EMAIL_FALLBACK_PROVIDER", "none"):
            result = email_service.send_verification_code("user@test.com")
        assert result["success"] is True
        assert mock_urlopen.call_count == 2

    @patch("urllib.request.urlopen")
    def test_agentsend_fail_fallback_to_luckycola(self, mock_urlopen):
        mock_urlopen.side_effect = [
            self._fake_response(b'{"error": "boom"}', 500),
        ]
        with patch.object(email_service, "AGENTSEND_INBOX_ID", "ibx_test"), \
             patch.object(email_service, "AGENTSEND_API_KEY", "key"), \
             patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "EMAIL_FALLBACK_PROVIDER", "luckycola"), \
             patch.object(email_service, "LUCKYCOLA_APP_KEY", "cola-key"), \
             patch("src.services.email_service._send_via_luckycola") as mock_lc:
            mock_lc.return_value = {"success": True, "message": "验证码已发送，请查收邮箱"}
            result = email_service.send_verification_code("user@test.com")
        assert result["success"] is True
        mock_lc.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_agentsend_fail_no_fallback(self, mock_urlopen):
        mock_urlopen.side_effect = [
            self._fake_response(b'{"error": "boom"}', 500),
        ]
        with patch.object(email_service, "AGENTSEND_INBOX_ID", "ibx_test"), \
             patch.object(email_service, "AGENTSEND_API_KEY", "key"), \
             patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "EMAIL_FALLBACK_PROVIDER", "none"):
            result = email_service.send_verification_code("user@test.com")
        assert result["success"] is False

    @patch("urllib.request.urlopen")
    def test_feedback_via_agentsend(self, mock_urlopen):
        mock_urlopen.side_effect = [
            self._fake_response(b'{"id": "msg_1"}', 202)
        ]
        with patch.object(email_service, "AGENTSEND_INBOX_ID", "ibx_test"), \
             patch.object(email_service, "AGENTSEND_API_KEY", "key"), \
             patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "AGENTSEND_FEEDBACK_TO", "admin@test.com"):
            result = email_service.send_feedback_email("bug", "Found a bug", "user@test.com")
        assert result["success"] is True
        assert "感谢" in result["message"]

    def test_sender_order_dedup(self):
        with patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "EMAIL_FALLBACK_PROVIDER", "agentsend"):
            assert email_service._sender_order() == ["agentsend"]

    def test_available_senders_requires_key(self):
        with patch.object(email_service, "EMAIL_PROVIDER", "agentsend"), \
             patch.object(email_service, "AGENTSEND_API_KEY", ""):
            assert email_service._available_senders() == []
