# -*- coding: utf-8 -*-
"""微信支付服务测试（离线：签名串 / 回调验签 / AES 解密 / 订单流程）"""
import base64
import datetime as dt
import json
import os
import time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509.oid import NameOID

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services import payment  # noqa: E402


from datetime import datetime, timedelta, timezone  # noqa: E402


def test_compute_renewed_expire_from_now():
    from src.services.payment import compute_renewed_expire
    tz = timezone(timedelta(hours=8))
    now = datetime.now(tz)
    out = compute_renewed_expire("", 1)
    expected = now.replace(year=now.year + (now.month == 12 and 1 or 0),
                           month=now.month % 12 + 1 if now.month != 12 else 1)
    assert datetime.fromisoformat(out).year == expected.year


def test_compute_renewed_expire_stacks():
    from src.services.payment import compute_renewed_expire
    # 未过期场景：以未来日期为 base，验证顺延叠加
    tz = timezone(timedelta(hours=8))
    base_dt = (datetime.now(tz) + timedelta(days=30)).replace(hour=10, minute=0, second=0, microsecond=0)
    base = base_dt.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    out = compute_renewed_expire(base, 3)
    total = base_dt.year * 12 + (base_dt.month - 1) + 3
    exp_year, exp_month0 = divmod(total, 12)
    exp_month = exp_month0 + 1
    assert out.startswith(f"{exp_year:04d}-{exp_month:02d}-{base_dt.day:02d}")
    out2 = compute_renewed_expire(out, 6)
    total2 = exp_year * 12 + (exp_month - 1) + 6
    exp2_year, exp2_month0 = divmod(total2, 12)
    exp2_month = exp2_month0 + 1
    assert out2.startswith(f"{exp2_year:04d}-{exp2_month:02d}-{base_dt.day:02d}")


def test_compute_renewed_expire_expired_base():
    from src.services.payment import compute_renewed_expire
    out = compute_renewed_expire("2020-01-01T00:00:00+08:00", 1)
    # 已过期：从当前时间起算，至少是 2026 年
    assert datetime.fromisoformat(out).year >= 2026


@pytest.fixture
def merchant_key(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path = tmp_path / "apiclient_key.pem"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return key, key_path


@pytest.fixture
def platform_cert(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "wechatpay-test")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1))
        .not_valid_after(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    cert_path = tmp_path / "wechatpay_platform.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return key, cert, cert_path


@pytest.fixture
def wechat_public_key(tmp_path):
    """微信支付公钥模式：下载得到的裸 PEM 公钥（BEGIN PUBLIC KEY）"""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path = tmp_path / "wechatpay_public_key.pem"
    key_path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    return key, key_path


class TestSignature:
    def test_build_authorization_format(self, merchant_key, monkeypatch):
        _, key_path = merchant_key
        monkeypatch.setattr(payment, "_private_key", None)
        monkeypatch.setattr(payment, "WECHAT_PAY_MCH_ID", "1900000001")
        monkeypatch.setattr(payment, "WECHAT_PAY_SERIAL_NO", "ABC123")
        monkeypatch.setattr(payment, "WECHAT_PAY_PRIVATE_KEY_PATH", str(key_path))
        auth = payment.build_authorization(
            "POST", "/v3/pay/transactions/native", '{"amount":{"total":100}}'
        )
        assert auth.startswith("WECHATPAY2-SHA256-RSA2048 ")
        for field in ("mchid=", "serial_no=", "nonce_str=", "timestamp=", "signature="):
            assert field in auth

    def test_verify_callback_signature(self, platform_cert, monkeypatch):
        sign_key, cert, cert_path = platform_cert
        monkeypatch.setattr(payment, "_platform_cert", None)
        monkeypatch.setattr(payment, "WECHAT_PAY_PLATFORM_CERT_PATH", str(cert_path))
        body = '{"id":"EV-1","resource_type":"encrypt-resource"}'
        timestamp = str(int(time.time()))
        nonce = "testnonce123"
        message = f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8")
        signature = base64.b64encode(
            sign_key.sign(message, padding.PKCS1v15(), hashes.SHA256())
        ).decode("utf-8")
        serial = f"{cert.serial_number:X}"
        assert payment.verify_callback_signature(serial, signature, timestamp, nonce, body)
        # 报文被篡改时验签必须失败
        assert not payment.verify_callback_signature(serial, signature, timestamp, nonce, body + "x")

    def test_verify_rejects_stale_timestamp(self, platform_cert, monkeypatch):
        sign_key, cert, cert_path = platform_cert
        monkeypatch.setattr(payment, "_platform_cert", None)
        monkeypatch.setattr(payment, "WECHAT_PAY_PLATFORM_CERT_PATH", str(cert_path))
        body = "{}"
        timestamp = str(int(time.time()) - 600)  # 超 5 分钟
        nonce = "testnonce123"
        message = f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8")
        signature = base64.b64encode(
            sign_key.sign(message, padding.PKCS1v15(), hashes.SHA256())
        ).decode("utf-8")
        serial = f"{cert.serial_number:X}"
        assert not payment.verify_callback_signature(serial, signature, timestamp, nonce, body)

    def test_verify_public_key_mode(self, wechat_public_key, monkeypatch):
        """公钥模式：Wechatpay-Serial 为 PUB_KEY_ID_xxx，用微信支付公钥验签"""
        sign_key, key_path = wechat_public_key
        monkeypatch.setattr(payment, "_public_key", None)
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", str(key_path))
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_ID", "PUB_KEY_ID_TEST123")
        body = '{"id":"EV-2","resource_type":"encrypt-resource"}'
        timestamp = str(int(time.time()))
        nonce = "testnonce456"
        message = f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8")
        signature = base64.b64encode(
            sign_key.sign(message, padding.PKCS1v15(), hashes.SHA256())
        ).decode("utf-8")
        assert payment.verify_callback_signature(
            "PUB_KEY_ID_TEST123", signature, timestamp, nonce, body
        )
        # 报文被篡改时验签必须失败
        assert not payment.verify_callback_signature(
            "PUB_KEY_ID_TEST123", signature, timestamp, nonce, body + "x"
        )

    def test_verify_public_key_mode_requires_config(self, monkeypatch):
        """公钥模式但未配置公钥路径：明确失败，不再误报证书序列号不匹配"""
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", "")
        monkeypatch.setattr(payment, "_candidate_cert_dirs", lambda: [])
        assert not payment.verify_callback_signature(
            "PUB_KEY_ID_TEST123", "sig", str(int(time.time())), "nonce", "{}"
        )

    def test_signtest_probe_goes_through_normal_verification(self, wechat_public_key,
                                                            monkeypatch):
        """签名探测流量（WECHATPAY/SIGNTEST/）按正常流程验签，验签失败即返回 False"""
        _, key_path = wechat_public_key
        monkeypatch.setattr(payment, "_public_key", None)
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", str(key_path))
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_ID", "")
        assert not payment.verify_callback_signature(
            "PUB_KEY_ID_TEST", "WECHATPAY/SIGNTEST/xxx",
            str(int(time.time())), "nonce", "{}",
        )


class TestVerifyKeyDiscovery:
    """公钥路径留空时按内容自动发现（官方下载文件名不固定，形如 1900009191_wxp_pub.pem）"""

    def _write_key(self, tmp_path, name):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        path = tmp_path / name
        path.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        return key, path

    def test_discover_by_content_ignoring_filename(self, tmp_path, monkeypatch):
        key, key_path = self._write_key(tmp_path, "1900009191_wxp_pub.pem")
        # 同目录放商户证书，确认不会被误当公钥（仅匹配 BEGIN PUBLIC KEY 裸公钥）
        (tmp_path / "apiclient_cert.pem").write_bytes(
            b"-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"
        )
        monkeypatch.setattr(payment, "_candidate_cert_dirs", lambda: [tmp_path])
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", "")
        assert payment.resolve_public_key_path() == key_path
        assert payment.has_callback_verify_key() is True

        monkeypatch.setattr(payment, "_public_key", None)
        body = '{"id":"EV-3"}'
        timestamp = str(int(time.time()))
        nonce = "nonce-discover"
        message = f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8")
        signature = base64.b64encode(
            key.sign(message, padding.PKCS1v15(), hashes.SHA256())
        ).decode("utf-8")
        assert payment.verify_callback_signature(
            "PUB_KEY_ID_0000000000000024101100397200000006", signature, timestamp, nonce, body
        )

    def test_missing_explicit_path_falls_back_to_discovery(self, tmp_path, monkeypatch):
        _, key_path = self._write_key(tmp_path, "wxp_pub.pem")
        monkeypatch.setattr(payment, "_candidate_cert_dirs", lambda: [tmp_path])
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", str(tmp_path / "nope.pem"))
        assert payment.resolve_public_key_path() == key_path

    def test_no_key_found_returns_none(self, tmp_path, monkeypatch):
        monkeypatch.setattr(payment, "_candidate_cert_dirs", lambda: [tmp_path])
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", "")
        monkeypatch.setattr(payment, "WECHAT_PAY_PLATFORM_CERT_PATH", "")
        assert payment.resolve_public_key_path() is None
        assert payment.has_callback_verify_key() is False

    def test_platform_cert_counts_as_verify_key(self, platform_cert, monkeypatch):
        _, _, cert_path = platform_cert
        monkeypatch.setattr(payment, "WECHAT_PAY_PLATFORM_CERT_PATH", str(cert_path))
        assert payment.has_callback_verify_key() is True


def _fake_httpx(monkeypatch, status_code, body, resp_headers):
    """替换 httpx.Client，捕获请求头并返回构造的应答"""
    captured = {}

    class FakeResponse:
        def __init__(self):
            self.status_code = status_code
            self.content = body.encode("utf-8")
            self.text = body
            self.headers = resp_headers

        def json(self):
            return json.loads(body)

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def request(self, method, url, headers=None, content=None):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = headers
            captured["content"] = content
            return FakeResponse()

    monkeypatch.setattr(payment.httpx, "Client", FakeClient)
    return captured


class TestResponseVerify:
    """应答验签：公钥模式请求头带公钥 ID，应答按公钥验签，验签失败舍弃应答"""

    @staticmethod
    def _sign(key, body, timestamp, nonce):
        return base64.b64encode(
            key.sign(
                f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8"),
                padding.PKCS1v15(), hashes.SHA256(),
            )
        ).decode("utf-8")

    @pytest.fixture
    def configured(self, merchant_key, wechat_public_key, monkeypatch):
        """商户私钥 + 微信支付公钥模式配置"""
        sign_key, pub_path = wechat_public_key
        _, priv_path = merchant_key
        monkeypatch.setattr(payment, "_private_key", None)
        monkeypatch.setattr(payment, "_public_key", None)
        monkeypatch.setattr(payment, "_response_key_missing_logged", False)
        monkeypatch.setattr(payment, "WECHAT_PAY_MCH_ID", "1117167533")
        monkeypatch.setattr(payment, "WECHAT_PAY_SERIAL_NO", "5C716AA2")
        monkeypatch.setattr(payment, "WECHAT_PAY_PRIVATE_KEY_PATH", str(priv_path))
        monkeypatch.setattr(payment, "WECHAT_PAY_PLATFORM_CERT_PATH", "")
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_PATH", str(pub_path))
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_ID", "PUB_KEY_ID_TEST")
        return sign_key

    def test_request_sends_public_key_serial_header(self, configured, monkeypatch):
        captured = _fake_httpx(monkeypatch, 200, "{}", {})
        payment._request("GET", "/v3/certificates")
        assert captured["headers"]["Wechatpay-Serial"] == "PUB_KEY_ID_TEST"

    def test_request_without_public_key_id_omits_header(self, configured, monkeypatch):
        monkeypatch.setattr(payment, "WECHAT_PAY_PUBLIC_KEY_ID", "")
        captured = _fake_httpx(monkeypatch, 200, "{}", {})
        payment._request("GET", "/v3/certificates")
        assert "Wechatpay-Serial" not in captured["headers"]

    def test_response_signature_verified(self, configured, monkeypatch):
        body = '{"code_url":"weixin://wxpay/bizpayurl?pr=abc"}'
        timestamp = str(int(time.time()))
        nonce = "resp-nonce"
        _fake_httpx(monkeypatch, 200, body, {
            "Wechatpay-Serial": "PUB_KEY_ID_TEST",
            "Wechatpay-Signature": self._sign(configured, body, timestamp, nonce),
            "Wechatpay-Timestamp": timestamp,
            "Wechatpay-Nonce": nonce,
        })
        assert payment._request("POST", "/v3/pay/transactions/native", {"a": 1}) == {
            "code_url": "weixin://wxpay/bizpayurl?pr=abc"
        }

    def test_response_signature_tampered_body_rejected(self, configured, monkeypatch):
        """应答报文被篡改：验签失败必须舍弃（抛错），不得当作正常应答使用"""
        timestamp = str(int(time.time()))
        nonce = "resp-nonce"
        signature = self._sign(configured, '{"code_url":"real"}', timestamp, nonce)
        _fake_httpx(monkeypatch, 200, '{"code_url":"tampered"}', {
            "Wechatpay-Serial": "PUB_KEY_ID_TEST",
            "Wechatpay-Signature": signature,
            "Wechatpay-Timestamp": timestamp,
            "Wechatpay-Nonce": nonce,
        })
        with pytest.raises(RuntimeError, match="应答验签失败"):
            payment._request("POST", "/v3/pay/transactions/native", {"a": 1})

    def test_response_without_matching_key_skipped(self, configured, monkeypatch):
        """应答由平台证书签名、本地只配了公钥：无法验签但不阻断主流程"""
        body = '{"code_url":"weixin://x"}'
        _fake_httpx(monkeypatch, 200, body, {
            "Wechatpay-Serial": "5C716AA20115739FD22CC2BAB4A7D6BA03AA0DA4",
            "Wechatpay-Signature": "whatever",
            "Wechatpay-Timestamp": str(int(time.time())),
            "Wechatpay-Nonce": "n",
        })
        assert payment._request("GET", "/v3/certificates") == {"code_url": "weixin://x"}

    def test_response_without_signature_headers_skipped(self, configured, monkeypatch):
        _fake_httpx(monkeypatch, 204, "", {})
        assert payment._request(
            "POST", "/v3/pay/transactions/out-trade-no/X/close", {"mchid": "1"}
        ) == {}


class TestDecrypt:
    def test_decrypt_callback_resource(self, monkeypatch):
        api_v3_key = "0123456789abcdef0123456789abcdef"  # 32 字节
        monkeypatch.setattr(payment, "WECHAT_PAY_API_V3_KEY", api_v3_key)
        nonce = "a" * 12
        aad = "transaction"
        plaintext = json.dumps(
            {"out_trade_no": "WX123", "trade_state": "SUCCESS", "transaction_id": "TX1"}
        ).encode("utf-8")
        ciphertext = base64.b64encode(
            AESGCM(api_v3_key.encode()).encrypt(nonce.encode(), plaintext, aad.encode())
        ).decode("utf-8")
        resource = {
            "algorithm": "AEAD_AES_256_GCM",
            "nonce": nonce,
            "associated_data": aad,
            "ciphertext": ciphertext,
        }
        result = payment.decrypt_callback_resource(resource)
        assert result["out_trade_no"] == "WX123"
        assert result["trade_state"] == "SUCCESS"


class TestOrderFlow:
    def test_close_order_sends_mchid(self, monkeypatch):
        captured = {}

        def fake_request(method, url_path, body=None):
            captured["method"] = method
            captured["url_path"] = url_path
            captured["body"] = body
            return {}

        monkeypatch.setattr(payment, "WECHAT_PAY_MCH_ID", "1900000001")
        monkeypatch.setattr(payment, "_request", fake_request)
        payment.close_order("WX123456")
        assert captured["method"] == "POST"
        assert captured["url_path"] == "/v3/pay/transactions/out-trade-no/WX123456/close"
        assert captured["body"] == {"mchid": "1900000001"}

    def test_refund_order_sends_total_amount(self, monkeypatch):
        """微信退款接口 amount.total（原订单金额）为必填，缺失会返回 PARAM_ERROR"""
        captured = {}

        def fake_request(method, url_path, body=None):
            captured["method"] = method
            captured["url_path"] = url_path
            captured["body"] = body
            return {}

        monkeypatch.setattr(payment, "_request", fake_request)
        payment.refund_order("WX123456", "RF123456", 1990, reason="用户申请")
        assert captured["method"] == "POST"
        assert captured["url_path"] == "/v3/refund/domestic/refunds"
        assert captured["body"]["amount"] == {"refund": 1990, "total": 1990, "currency": "CNY"}
        assert captured["body"]["out_trade_no"] == "WX123456"
        assert captured["body"]["out_refund_no"] == "RF123456"
        assert captured["body"]["reason"] == "用户申请"

    def test_refund_order_uses_explicit_total(self, monkeypatch):
        """显式传入原订单金额时以传入值为准（支持原单金额与退款金额不一致）"""
        captured = {}

        def fake_request(method, url_path, body=None):
            captured["body"] = body
            return {}

        monkeypatch.setattr(payment, "_request", fake_request)
        payment.refund_order("WX123456", "RF123456", 500, total_fen=1990)
        assert captured["body"]["amount"] == {"refund": 500, "total": 1990, "currency": "CNY"}

    def test_payment_order_flow(self, temp_db):
        user_id = "pay-user-001"
        temp_db.create_user(
            user_id=user_id, username="payuser",
            email="pay@example.com", password_hash="hash123",
        )
        order = temp_db.create_payment_order(user_id, "WX123456", "Pro 版", 1990, "pro")
        assert order["status"] == "PENDING"
        assert order["amount_fen"] == 1990
        assert temp_db.get_payment_order_by_out_trade_no("WX123456")["id"] == order["id"]

        paid = temp_db.mark_payment_order_paid("WX123456", "TX999", "{}")
        assert paid["status"] == "PAID"
        assert paid["transaction_id"] == "TX999"
        user = temp_db.get_user_by_id(user_id)
        assert user["plan"] == "pro"

        # 幂等：重复标记不改变结果
        again = temp_db.mark_payment_order_paid("WX123456", "TX1000", "{}")
        assert again["status"] == "PAID"
        assert again["transaction_id"] == "TX999"

    def test_payment_order_list_and_close(self, temp_db):
        user_id = "pay-user-002"
        temp_db.create_user(
            user_id=user_id, username="payuser2",
            email="pay2@example.com", password_hash="hash123",
        )
        temp_db.create_payment_order(user_id, "WX999001", "企业版", 19900, "enterprise")
        orders = temp_db.list_payment_orders(user_id)
        assert len(orders) == 1
        updated = temp_db.update_payment_order(orders[0]["id"], status="CLOSED")
        assert updated["status"] == "CLOSED"

    def test_refund_db_flow(self, temp_db):
        user_id = "pay-user-003"
        temp_db.create_user(
            user_id=user_id, username="payuser3",
            email="pay3@example.com", password_hash="hash123",
        )
        order = temp_db.create_payment_order(user_id, "WXREF001", "Pro 版", 1990, "pro")
        temp_db.mark_payment_order_paid("WXREF001", "TX1", "")
        refund = temp_db.create_refund(order["id"], user_id, "RF001", 1990, "用户申请")
        assert refund["status"] == "PROCESSING"
        assert temp_db.get_refund_by_out_refund_no("RF001")["id"] == refund["id"]

        updated = temp_db.mark_refund_success("RF001", "WX-REF-1", "{}")
        assert updated["status"] == "SUCCESS"
        assert temp_db.get_payment_order(order["id"])["status"] == "REFUNDED"
        assert len(temp_db.list_refunds_by_order(order["id"])) == 1

    def test_expired_pending_orders(self, temp_db):
        user_id = "pay-user-004"
        temp_db.create_user(
            user_id=user_id, username="payuser4",
            email="pay4@example.com", password_hash="hash123",
        )
        temp_db.create_payment_order(user_id, "WXEXP01", "Pro 版", 1990, "pro",
                                     time_expire="2000-01-01T00:00:00+08:00")
        temp_db.create_payment_order(user_id, "WXEXP02", "Pro 版", 1990, "pro",
                                     time_expire="2099-01-01T00:00:00+08:00")
        expired = temp_db.list_expired_pending_orders("2026-01-01T00:00:00+08:00")
        assert {o["out_trade_no"] for o in expired} == {"WXEXP01"}
