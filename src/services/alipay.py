# -*- coding: utf-8 -*-
"""支付宝订单码支付（alipay.trade.precreate）客户端（手动实现）。

- 产品：订单码支付（商家生成收款二维码，用户用支付宝 App 扫码支付）
- 加签：RSA2（SHA-256WithRSA），请求参数除 sign/sign_type 外按 key 升序拼接 k=v&...（空值剔除）后签名
- 私钥：非 Java 语言使用沙箱返回的 appPrivatePkcsKey（PKCS#1 原始 base64，不带 PEM 头尾，代码内原样解码，禁止格式转换）
- 公钥：支付宝公钥 alipayPublicKey（原始 base64，不带 PEM 头尾）
- 时间戳：yyyy-MM-dd HH:mm:ss（非 ISO 格式）
- 异步通知：必须先验签（RSA2），仅 TRADE_SUCCESS / TRADE_FINISHED 视为支付成功
- 同步响应：HTTPS + code==10000 判断；如需进一步加固可自行增加同步响应签名校验

本实现与微信支付 src/services/payment.py 一致为手动签名，原因：官方 alipay-sdk-python
依赖的 rsa 库 4.9+ 已移除对 str 消息的验签支持，其 verify_with_rsa 传入 str 会触发断言失败，
导致 SDK 的 execute() 响应验签在该环境下不可用。

上线前务必切换生产网关 https://openapi.alipay.com/gateway.do 并替换正式 appId/应用私钥/支付宝公钥。
"""
import base64
import json
import logging
from datetime import datetime

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from src import config

logger = logging.getLogger(__name__)

# 仅这两个状态视为支付成功；其余（WAIT_BUYER_PAY / TRADE_CLOSED 等）不算成功
PAID_STATUSES = {"TRADE_SUCCESS", "TRADE_FINISHED"}
WAIT_BUYER_PAY = "WAIT_BUYER_PAY"
# 订单码支付产品码
PRODUCT_CODE = "QR_CODE_OFFLINE"
# 退款查询返回的退款成功状态
REFUND_SUCCESS = "REFUND_SUCCESS"
# 网关请求超时（秒）
TIMEOUT_SECONDS = 15

_private_key = None
_public_key = None


def is_configured() -> bool:
    """是否已具备发起真实支付宝请求的必要配置（待填键值补齐前为 False）"""
    return bool(
        config.ALIPAY_APP_ID
        and config.ALIPAY_APP_PRIVATE_KEY
        and config.ALIPAY_PUBLIC_KEY
        and config.ALIPAY_GATEWAY
    )


def _decode_key(value: str):
    """将配置中的密钥（原始 base64 或带 PEM 头尾）解码为 (kind, bytes)"""
    text = value.strip()
    if "BEGIN" in text:
        return "pem", text.encode("utf-8")
    return "der", base64.b64decode(text)


def _load_private_key():
    """加载应用私钥：PKCS#1 原始 base64（沙箱 appPrivatePkcsKey）原样解码，兼容 PEM"""
    global _private_key
    if _private_key is None:
        kind, raw = _decode_key(config.ALIPAY_APP_PRIVATE_KEY)
        if kind == "pem":
            _private_key = serialization.load_pem_private_key(raw, password=None)
        else:
            try:
                _private_key = serialization.load_der_private_key(raw, password=None)
            except ValueError:
                # PKCS#1 DER 兜底：补 PEM 头尾后按 PEM 加载（仅解码，不改动密钥内容）
                _private_key = serialization.load_pem_private_key(
                    b"-----BEGIN RSA PRIVATE KEY-----\n" + raw
                    + b"\n-----END RSA PRIVATE KEY-----",
                    password=None,
                )
    return _private_key


def _load_public_key():
    """加载支付宝公钥：SubjectPublicKeyInfo 原始 base64 原样解码，兼容 PEM"""
    global _public_key
    if _public_key is None:
        kind, raw = _decode_key(config.ALIPAY_PUBLIC_KEY)
        if kind == "pem":
            _public_key = serialization.load_pem_public_key(raw)
        else:
            try:
                _public_key = serialization.load_der_public_key(raw)
            except ValueError:
                _public_key = serialization.load_pem_public_key(
                    b"-----BEGIN PUBLIC KEY-----\n" + raw
                    + b"\n-----END PUBLIC KEY-----"
                )
    return _public_key


def _build_sign_content(params: dict) -> str:
    """构造待签名/待验签串：除 sign/sign_type 外按 key 升序拼接，空值剔除"""
    to_sign = {
        k: v for k, v in params.items()
        if k not in ("sign", "sign_type") and v not in (None, "")
    }
    return "&".join(f"{k}={to_sign[k]}" for k in sorted(to_sign))


def _sign(params: dict) -> str:
    """RSA2（SHA-256WithRSA）签名"""
    content = _build_sign_content(params)
    signature = _load_private_key().sign(
        content.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256()
    )
    return base64.b64encode(signature).decode("utf-8")


def _request(api_method: str, biz_content: dict, notify_url: str = "") -> dict:
    """向支付宝网关发起表单请求，返回解析后的完整响应 dict"""
    params = {
        "app_id": config.ALIPAY_APP_ID,
        "method": api_method,
        "format": "JSON",
        "charset": "utf-8",
        "sign_type": "RSA2",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "version": "1.0",
        "biz_content": json.dumps(biz_content, ensure_ascii=False, separators=(",", ":")),
    }
    if notify_url:
        params["notify_url"] = notify_url
    params["sign"] = _sign(params)
    resp = httpx.post(config.ALIPAY_GATEWAY, data=params, timeout=TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


def _check(result: dict, response_key: str, action: str) -> dict:
    """校验业务响应，code 非 10000 时抛出异常"""
    payload = result.get(response_key) or {}
    if payload.get("code") != "10000":
        sub_code = payload.get("sub_code") or payload.get("code")
        sub_msg = payload.get("sub_msg") or payload.get("msg") or "未知错误"
        raise RuntimeError(f"支付宝{action}失败({sub_code}): {sub_msg}")
    return payload


def create_qr_order(out_trade_no: str, total_amount: str, subject: str,
                    notify_url: str = "", timeout_express: str = "") -> dict:
    """预下单生成支付二维码（alipay.trade.precreate）

    返回响应中 qr_code 为二维码链接串（有效期 2 小时），前端据此生成二维码图片。
    """
    biz_content = {
        "out_trade_no": out_trade_no,
        "total_amount": total_amount,
        "subject": subject,
        "product_code": PRODUCT_CODE,
    }
    if timeout_express:
        biz_content["timeout_express"] = timeout_express
    result = _request("alipay.trade.precreate", biz_content, notify_url=notify_url)
    return _check(result, "alipay_trade_precreate_response", "预下单")


def query_order(out_trade_no: str) -> dict:
    """主动查询交易状态（alipay.trade.query）"""
    biz_content = {"out_trade_no": out_trade_no}
    result = _request("alipay.trade.query", biz_content)
    return _check(result, "alipay_trade_query_response", "交易查询")


def cancel_order(out_trade_no: str) -> dict:
    """撤销/关闭未支付交易（alipay.trade.cancel）"""
    biz_content = {"out_trade_no": out_trade_no}
    result = _request("alipay.trade.cancel", biz_content)
    return _check(result, "alipay_trade_cancel_response", "撤销")


def refund_order(out_trade_no: str, out_request_no: str, refund_amount: str,
                 reason: str = "") -> dict:
    """退款（alipay.trade.refund），fund_change=Y 表示资金已变更"""
    biz_content = {
        "out_trade_no": out_trade_no,
        "out_request_no": out_request_no,
        "refund_amount": refund_amount,
    }
    if reason:
        biz_content["refund_reason"] = reason
    result = _request("alipay.trade.refund", biz_content)
    return _check(result, "alipay_trade_refund_response", "退款")


def refund_query(out_trade_no: str, out_request_no: str) -> dict:
    """查询退款状态（alipay.trade.fastpay.refund.query）"""
    biz_content = {
        "out_trade_no": out_trade_no,
        "out_request_no": out_request_no,
    }
    result = _request("alipay.trade.fastpay.refund.query", biz_content)
    return _check(result, "alipay_trade_fastpay_refund_query_response", "退款查询")


def amount_yuan(amount_fen: int) -> str:
    """分 -> 元（两位小数字符串）。支付宝金额单位为元，精确到小数点后两位。"""
    return f"{amount_fen / 100:.2f}"


def verify_notify_signature(params: dict) -> bool:
    """校验支付宝异步通知签名（RSA2）。

    待验签串：除 sign/sign_type 外，其余参数按 key 升序拼接为 k=v&...（剔除空值）。
    """
    if not params:
        return False
    sign = params.get("sign", "")
    if not sign:
        return False
    content = _build_sign_content(params)
    try:
        _load_public_key().verify(
            base64.b64decode(sign),
            content.encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("支付宝异步通知验签失败: %s", exc)
        return False
