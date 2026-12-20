# -*- coding: utf-8 -*-
"""支付宝订单码支付服务测试（离线：金额转换 / 配置 / RSA2 通知验签）"""
import base64
import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

os.environ["SKIP_CONFIG_VALIDATION"] = "1"

from src.services import alipay  # noqa: E402


@pytest.fixture
def rsa_keypair():
    """生成 RSA2 密钥对：返回支付宝公钥（SubjectPublicKeyInfo base64）与 rsa 私钥对象"""
    import rsa as rsa_lib

    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_der = priv.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    alipay_public_key = base64.b64encode(pub_der).decode("utf-8")
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    rsa_priv = rsa_lib.PrivateKey.load_pkcs1(priv_pem)
    return alipay_public_key, rsa_priv


class TestAmount:
    def test_amount_yuan(self):
        assert alipay.amount_yuan(1990) == "19.90"
        assert alipay.amount_yuan(19900) == "199.00"
        assert alipay.amount_yuan(1) == "0.01"


class TestConfigured:
    def test_is_configured_empty(self, monkeypatch):
        monkeypatch.setattr(alipay.config, "ALIPAY_APP_ID", "")
        monkeypatch.setattr(alipay.config, "ALIPAY_APP_PRIVATE_KEY", "")
        monkeypatch.setattr(alipay.config, "ALIPAY_PUBLIC_KEY", "")
        assert not alipay.is_configured()

    def test_is_configured_ready(self, monkeypatch):
        monkeypatch.setattr(alipay.config, "ALIPAY_APP_ID", "2019072600000001")
        monkeypatch.setattr(alipay.config, "ALIPAY_APP_PRIVATE_KEY", "MIIE...")
        monkeypatch.setattr(alipay.config, "ALIPAY_PUBLIC_KEY", "MIIB...")
        monkeypatch.setattr(
            alipay.config, "ALIPAY_GATEWAY",
            "https://openapi-sandbox.dl.alipaydev.com/gateway.do",
        )
        assert alipay.is_configured()


class TestNotifyVerify:
    def test_verify_valid_rsa2(self, rsa_keypair, monkeypatch):
        import rsa as rsa_lib

        alipay_public_key, rsa_priv = rsa_keypair
        monkeypatch.setattr(alipay.config, "ALIPAY_PUBLIC_KEY", alipay_public_key)
        params = {
            "app_id": "2019072600000001",
            "out_trade_no": "ALI123",
            "total_amount": "19.90",
            "trade_status": "TRADE_SUCCESS",
            "trade_no": "2026082522001400000000000001",
            "notify_id": "abc123",
            "notify_type": "trade_status_sync",
            "sign_type": "RSA2",
        }
        to_sign = {k: v for k, v in params.items() if k not in ("sign", "sign_type") and v}
        message = "&".join(f"{k}={to_sign[k]}" for k in sorted(to_sign))
        sign = base64.b64encode(
            rsa_lib.sign(message.encode("utf-8"), rsa_priv, "SHA-256")
        ).decode("utf-8")
        params["sign"] = sign

        assert alipay.verify_notify_signature(params) is True

    def test_verify_tampered_fails(self, rsa_keypair, monkeypatch):
        import rsa as rsa_lib

        alipay_public_key, rsa_priv = rsa_keypair
        monkeypatch.setattr(alipay.config, "ALIPAY_PUBLIC_KEY", alipay_public_key)
        params = {"out_trade_no": "ALI123", "total_amount": "19.90"}
        message = "&".join(f"{k}={params[k]}" for k in sorted(params))
        sign = base64.b64encode(
            rsa_lib.sign(message.encode("utf-8"), rsa_priv, "SHA-256")
        ).decode("utf-8")
        params["sign"] = sign
        params["out_trade_no"] = "ALI999"  # 篡改后验签必须失败
        assert alipay.verify_notify_signature(params) is False

    def test_missing_sign_fails(self):
        assert alipay.verify_notify_signature({"out_trade_no": "ALI123"}) is False
