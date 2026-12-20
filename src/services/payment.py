# -*- coding: utf-8 -*-
"""微信支付 Native 支付（APIv3）客户端。

参考实现（非官方 SDK，非官方维护）：
- 接口细节以微信支付官方文档为准：Native 下单 / 商户订单号查询订单 / 关闭订单 / 支付成功回调通知
- 请求签名：WECHATPAY2-SHA256-RSA2048，使用商户 API 证书私钥
- 回调验签：公钥模式（Wechatpay-Serial 形如 PUB_KEY_ID_xxx，新商户号默认）
  或平台证书模式（二选一，按回调 Serial 前缀自动选择）
  公钥路径留空时，自动在 data/certs 等目录按内容（BEGIN PUBLIC KEY）发现公钥文件
- 应答验签：公钥模式下请求头带微信支付公钥 ID，应答按同一套密钥验签，失败即舍弃
- 回调解密：AEAD_AES_256_GCM，密钥为 APIv3 密钥

请开发人员自行审查代码逻辑，上线前充分测试；AI 生成代码不保证正确性，亦不对其承担责任。
"""
import base64
import calendar
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509 import load_pem_x509_certificate

from src.config import (
    WECHAT_PAY_APP_ID,
    WECHAT_PAY_MCH_ID,
    WECHAT_PAY_SERIAL_NO,
    WECHAT_PAY_API_V3_KEY,
    WECHAT_PAY_PRIVATE_KEY_PATH,
    WECHAT_PAY_PLATFORM_CERT_PATH,
    WECHAT_PAY_PUBLIC_KEY_PATH,
    WECHAT_PAY_PUBLIC_KEY_ID,
    WECHAT_PAY_NOTIFY_URL,
    WECHAT_PAY_API_BASE,
)

logger = logging.getLogger(__name__)

SCHEME = "WECHATPAY2-SHA256-RSA2048"
CNY = "CNY"
CALLBACK_MAX_SKEW_SECONDS = 300  # 回调时间戳允许的最大偏差（官方建议 5 分钟）
ORDER_EXPIRE_MINUTES = 10        # 支付结束时间：下单后默认 10 分钟

_private_key = None
_platform_cert = None
_public_key = None
# 「应答由平台证书签名、本地无平台证书」的告警只打一次，避免刷屏
_response_key_missing_logged = False

# 公钥模式下 Wechatpay-Serial 的固定前缀
PUBLIC_KEY_SERIAL_PREFIX = "PUB_KEY_ID_"
# 裸 PEM 公钥标识：用于在证书目录中按内容自动发现微信支付公钥文件
PUBLIC_KEY_PEM_MARKER = b"BEGIN PUBLIC KEY"
# 官方签名探测流量前缀：仅用于日志识别，不改变验签流程
SIGNTEST_PREFIX = "WECHATPAY/SIGNTEST/"


def is_configured() -> bool:
    """是否已具备发起真实微信支付请求的必要配置"""
    return bool(
        WECHAT_PAY_APP_ID
        and WECHAT_PAY_MCH_ID
        and WECHAT_PAY_SERIAL_NO
        and WECHAT_PAY_API_V3_KEY
        and WECHAT_PAY_PRIVATE_KEY_PATH
    )


def _load_private_key():
    """加载商户 API 证书私钥（apiclient_key.pem）"""
    global _private_key
    if _private_key is None:
        path = Path(WECHAT_PAY_PRIVATE_KEY_PATH)
        if not path.exists():
            raise RuntimeError(f"商户 API 证书私钥不存在: {path}")
        with open(path, "rb") as f:
            _private_key = serialization.load_pem_private_key(f.read(), password=None)
    return _private_key


def _load_platform_cert():
    """加载微信支付平台证书（用于回调验签）"""
    global _platform_cert
    if _platform_cert is None:
        path = Path(WECHAT_PAY_PLATFORM_CERT_PATH)
        if not path.exists():
            raise RuntimeError(f"微信支付平台证书不存在: {path}")
        with open(path, "rb") as f:
            _platform_cert = load_pem_x509_certificate(f.read())
    return _platform_cert


def _candidate_cert_dirs() -> list:
    """验签密钥可能存放的目录（按显式配置推导，最后兜底项目 data/certs）"""
    dirs = []
    for raw in (WECHAT_PAY_PUBLIC_KEY_PATH, WECHAT_PAY_PLATFORM_CERT_PATH,
                WECHAT_PAY_PRIVATE_KEY_PATH):
        if not raw:
            continue
        parent = Path(raw).expanduser().parent
        if parent not in dirs:
            dirs.append(parent)
    default_dir = Path(__file__).resolve().parents[2] / "data" / "certs"
    if default_dir not in dirs:
        dirs.append(default_dir)
    return dirs


def _discover_public_key_path():
    """按内容在候选目录中发现微信支付公钥文件

    官方下载文件名形如 1900009191_wxp_pub.pem，文件名不可预期，因此按内容识别；
    只匹配 BEGIN PUBLIC KEY 裸公钥，避免把商户证书 apiclient_cert.pem 误当公钥。
    """
    for directory in _candidate_cert_dirs():
        if not directory.is_dir():
            continue
        try:
            candidates = sorted(p for p in directory.iterdir() if p.is_file())
        except OSError:
            continue
        for candidate in candidates:
            try:
                if PUBLIC_KEY_PEM_MARKER in candidate.read_bytes():
                    return candidate
            except OSError:
                continue
    return None


def resolve_public_key_path():
    """返回回调验签用的微信支付公钥路径：显式配置优先，缺失时按目录内容自动发现"""
    if WECHAT_PAY_PUBLIC_KEY_PATH:
        path = Path(WECHAT_PAY_PUBLIC_KEY_PATH).expanduser()
        if path.is_file():
            return path
        logger.warning(
            "WECHAT_PAY_PUBLIC_KEY_PATH 指向的文件不存在: %s，改为在证书目录中自动发现", path
        )
    found = _discover_public_key_path()
    if found is not None:
        logger.info("已自动发现微信支付公钥文件: %s", found)
    return found


def has_callback_verify_key() -> bool:
    """是否具备回调验签密钥（微信支付公钥或平台证书至少其一可用）"""
    if WECHAT_PAY_PLATFORM_CERT_PATH and Path(
            WECHAT_PAY_PLATFORM_CERT_PATH).expanduser().is_file():
        return True
    return resolve_public_key_path() is not None


def _load_public_key():
    """加载微信支付公钥（公钥模式，用于回调验签）"""
    global _public_key
    if _public_key is None:
        path = resolve_public_key_path()
        if path is None:
            raise RuntimeError(
                "未找到微信支付公钥文件，请配置 WECHAT_PAY_PUBLIC_KEY_PATH "
                f"或将公钥 PEM 放入以下目录之一: {[str(d) for d in _candidate_cert_dirs()]}"
            )
        data = path.read_bytes()
        try:
            _public_key = serialization.load_pem_public_key(data)
        except ValueError:
            # 兼容下载到的是 X.509 证书（内含同一公钥）的情况
            _public_key = load_pem_x509_certificate(data).public_key()
    return _public_key


def build_authorization(method: str, canonical_url: str, body: str) -> str:
    """构造 APIv3 请求 Authorization 头。

    签名串（五行，含行尾 \\n）：
        HTTP请求方法\\n URL\\n 时间戳\\n 随机串\\n 请求报文主体\\n
    """
    timestamp = str(int(time.time()))
    nonce = uuid.uuid4().hex
    sign_str = f"{method}\n{canonical_url}\n{timestamp}\n{nonce}\n{body}\n"
    signature = base64.b64encode(
        _load_private_key().sign(sign_str.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
    ).decode("utf-8")
    return (
        f'{SCHEME} mchid="{WECHAT_PAY_MCH_ID}",serial_no="{WECHAT_PAY_SERIAL_NO}",'
        f'nonce_str="{nonce}",timestamp="{timestamp}",signature="{signature}"'
    )


def _request(method: str, url_path: str, body: Optional[dict] = None) -> dict:
    """发起带签名的 APIv3 请求；url_path 含查询串（签名与请求使用同一 canonical URL）

    公钥模式下请求头带 Wechatpay-Serial（微信支付公钥 ID），微信支付据此按公钥
    方案对答应对签名；应答验签失败即舍弃该应答。
    """
    body_str = json.dumps(body, ensure_ascii=False) if body is not None else ""
    authorization = build_authorization(method, url_path, body_str)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "ai-literature-compare/1.0",
    }
    if WECHAT_PAY_PUBLIC_KEY_ID:
        headers["Wechatpay-Serial"] = WECHAT_PAY_PUBLIC_KEY_ID
    url = WECHAT_PAY_API_BASE + url_path
    with httpx.Client(timeout=15.0) as client:
        resp = client.request(
            method, url, headers=headers, content=body_str.encode("utf-8")
        )
    # Request-ID 用于排查问题，建议始终记录
    request_id = resp.headers.get("Request-ID")
    logger.info(
        "WeChatPay %s %s -> %s (Request-ID=%s)",
        method, url_path, resp.status_code, request_id,
    )
    if verify_response_signature(resp.headers, resp.content.decode("utf-8")) is False:
        raise RuntimeError(f"微信支付应答验签失败，已舍弃该应答 (Request-ID={request_id})")
    if resp.status_code >= 400:
        raise RuntimeError(
            f"微信支付接口调用失败 {resp.status_code}: {resp.text}"
        )
    return resp.json() if resp.content else {}


def compute_time_expire(minutes: int = ORDER_EXPIRE_MINUTES) -> str:
    """计算支付结束时间（rfc3339，东八区），用于下单与本地超时关单"""
    expire = datetime.now(timezone(timedelta(hours=8))) + timedelta(minutes=minutes)
    return expire.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _parse_iso(value: str, tz):
    """解析 rfc3339 / iso 时间串（无时区按东八区），失败或为空返回 None"""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def add_months(base_iso: str, months: int) -> str:
    """在给定时间上顺延 N 个月（rfc3339 东八区），不做「早于当前时间就从当前时间起算」的钳制。

    重放历史订单时必须用它：存量订单的时长要从它的支付时间起算，否则每次重算都会
    把旧订单的时长重新从今天开始，会员被无限顺延。
    """
    tz = timezone(timedelta(hours=8))
    base = _parse_iso(base_iso, tz) or datetime.now(tz)
    total = base.year * 12 + (base.month - 1) + months
    year, month0 = divmod(total, 12)
    month = month0 + 1
    day = min(base.day, calendar.monthrange(year, month)[1])
    return base.replace(year=year, month=month, day=day).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def compute_renewed_expire(base_expire: str, months: int, now: datetime = None) -> str:
    """按月份顺延计算会员到期时间（rfc3339 东八区）。
    base_expire 为空则从当前时间起算；未过期则顺延叠加；已过期则从当前时间起算。
    ``now`` 允许调用方传入同一个时间源（如打 paid_at 的那个时刻），保证
    「支付时间」与「到期时间」严格自洽，且与宿主机时区无关。"""
    tz = timezone(timedelta(hours=8))
    now = now or datetime.now(tz)
    base = _parse_iso(base_expire, tz)
    if base is None or base < now:
        base = now
    return add_months(base.isoformat(), months)


def resolve_order_months(order) -> int:
    """解析订单实际授予的会员月数（0 = 一次性/永久）。

    订单自带 months>0 时直接采用；months==0 不能一律当成「永久」——设计月费/年费
    之前的存量订单（period 为空）也是 0，需要按套餐配置的周期回推，否则一笔 ¥19.9
    的历史订单会被当成终身会员。真正的一次性套餐（企业版 once，months=0）仍返回 0。
    """
    from src.config import PAYMENT_PLANS, get_plan_period

    def _get(name, default=None):
        try:
            value = order[name]
        except (KeyError, IndexError, TypeError):
            return default
        return default if value is None else value

    months = int(_get("months", 0) or 0)
    if months > 0:
        return months
    plan = _get("plan", "") or ""
    period = _get("period", "") or ""
    period_cfg = get_plan_period(plan, period) if period else None
    if period_cfg is None:
        # 存量订单（period 为空）或已下线周期：回退到该套餐的首个周期
        periods = (PAYMENT_PLANS.get(plan) or {}).get("periods") or {}
        if not periods:
            return 0
        period_cfg = next(iter(periods.values()))
    return int(period_cfg.get("months") or 0)


def native_create_order(out_trade_no: str, description: str, amount_fen: int,
                        attach: str = "", notify_url: str = "") -> dict:
    """Native 下单，返回 {code_url}"""
    body = {
        "appid": WECHAT_PAY_APP_ID,
        "mchid": WECHAT_PAY_MCH_ID,
        "description": description,
        "out_trade_no": out_trade_no,
        "notify_url": notify_url or WECHAT_PAY_NOTIFY_URL,
        "amount": {"total": amount_fen, "currency": CNY},
    }
    if attach:
        body["attach"] = attach[:128]
    body["time_expire"] = compute_time_expire()
    return _request("POST", "/v3/pay/transactions/native", body)


def query_order(out_trade_no: str) -> dict:
    """商户订单号查询订单"""
    url_path = f"/v3/pay/transactions/out-trade-no/{out_trade_no}?mchid={WECHAT_PAY_MCH_ID}"
    return _request("GET", url_path)


def close_order(out_trade_no: str) -> dict:
    """关闭未支付订单（请求体必须携带 mchid，必填）"""
    url_path = f"/v3/pay/transactions/out-trade-no/{out_trade_no}/close"
    return _request("POST", url_path, {"mchid": WECHAT_PAY_MCH_ID})


def refund_order(out_trade_no: str, out_refund_no: str, refund_fen: int,
                 total_fen: Optional[int] = None, reason: str = "",
                 notify_url: str = "") -> dict:
    """申请退款。transaction_id 与 out_trade_no 二选一，此处用商户订单号。

    amount.total（原订单金额）为微信支付必填项，缺失会返回 PARAM_ERROR；
    未显式传入时按全额退款处理（total = refund）。
    """
    if total_fen is None:
        total_fen = refund_fen
    body = {
        "out_trade_no": out_trade_no,
        "out_refund_no": out_refund_no,
        "amount": {"refund": refund_fen, "total": total_fen, "currency": CNY},
    }
    if reason:
        body["reason"] = reason[:80]
    if notify_url:
        body["notify_url"] = notify_url
    return _request("POST", "/v3/refund/domestic/refunds", body)


def query_refund(out_refund_no: str) -> dict:
    """查询单笔退款（通过商户退款单号）"""
    url_path = f"/v3/refund/domestic/refunds/{out_refund_no}"
    return _request("GET", url_path)


# 渠道明确表示「没有这笔退款单」的应答特征（微信 RESOURCE_NOT_EXISTS / 支付宝退款单不存在）
REFUND_NOT_FOUND_MARKERS = (
    "RESOURCE_NOT_EXISTS",
    "退款单不存在",
    "REFUND_NOT_EXIST",
    "ACQ.TRADE_NOT_EXIST",
)


def is_refund_not_found_error(exc: Exception) -> bool:
    """渠道是否明确表示该退款单不存在。

    这类应答是终态：该退款单在渠道侧根本不存在，不可能再到账。
    调用方应按「退款未受理」收尾（退款单置 CLOSED），而不是当成可重试的
    接口故障一直查下去，否则退款单会永远停在 PROCESSING：用户既没收到退款，
    也无法重新申请。
    """
    text = str(exc)
    return any(marker in text for marker in REFUND_NOT_FOUND_MARKERS)


def _verify_signature_with_key(key, signature: str, timestamp: str, nonce: str,
                               raw_body: str) -> bool:
    """用指定密钥验证签名串（三行：时间戳/随机串/报文主体）"""
    if signature.startswith(SIGNTEST_PREFIX):
        # 官方签名探测流量：不特殊放行，按正常流程验签（失败即视为验签不通过）
        logger.warning("收到微信支付签名探测流量（%s...），按正常流程验签", SIGNTEST_PREFIX)
    message = f"{timestamp}\n{nonce}\n{raw_body}\n".encode("utf-8")
    key.verify(
        base64.b64decode(signature),
        message,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    return True


def verify_callback_signature(serial: str, signature: str, timestamp: str,
                              nonce: str, raw_body: str) -> bool:
    """校验微信支付回调签名（验签串三行：时间戳/随机串/报文主体）

    按 Wechatpay-Serial 自动选择验签密钥：
    - 以 PUB_KEY_ID_ 开头 → 微信支付公钥模式（新商户号默认）
    - 其他 → 平台证书模式（序列号比对）
    """
    try:
        if abs(int(time.time()) - int(timestamp)) > CALLBACK_MAX_SKEW_SECONDS:
            logger.warning("微信支付回调时间戳超出允许偏差，疑似重放")
            return False
        key = _select_verify_key(serial)
        if key is None:
            return False
        return _verify_signature_with_key(key, signature, timestamp, nonce, raw_body)
    except Exception as exc:  # noqa: BLE001
        logger.warning("微信支付回调验签失败（Wechatpay-Serial=%s）: %s", serial, exc)
        return False


def verify_response_signature(headers, raw_body: str) -> Optional[bool]:
    """校验微信支付应答签名（应答头 Wechatpay-Signature/Serial/Timestamp/Nonce）

    返回 True=验签通过；False=验签失败（调用方应舍弃该应答）；None=本地无对应密钥
    或应答未带签名头（如 204 无内容应答、文件下载类接口）而跳过。
    """
    serial = headers.get("Wechatpay-Serial", "")
    signature = headers.get("Wechatpay-Signature", "")
    timestamp = headers.get("Wechatpay-Timestamp", "")
    if not (serial and signature and timestamp):
        return None
    try:
        if abs(int(time.time()) - int(timestamp)) > CALLBACK_MAX_SKEW_SECONDS:
            logger.warning("微信支付应答时间戳超出允许偏差 (Wechatpay-Serial=%s)", serial)
            return False
        key = _select_verify_key(serial)
        if key is None:
            # 例如应答仍由平台证书签名、而本地只配了微信支付公钥：无法验签但不阻断主流程
            global _response_key_missing_logged
            if not _response_key_missing_logged:
                _response_key_missing_logged = True
                logger.warning(
                    "应答由 %s 签名，本地无对应验签密钥，已跳过应答验签"
                    "（若长期出现请确认商户平台「公钥切换」已开启）", serial,
                )
            return None
        return _verify_signature_with_key(
            key, signature, timestamp, headers.get("Wechatpay-Nonce", ""), raw_body
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("微信支付应答验签失败（Wechatpay-Serial=%s）: %s", serial, exc)
        return False


def _select_verify_key(serial: str):
    """按 Wechatpay-Serial 选择验签公钥；无法确定时返回 None 并记录原因"""
    if serial.startswith(PUBLIC_KEY_SERIAL_PREFIX):
        if resolve_public_key_path() is None:
            logger.error(
                "报文由微信支付公钥签名（%s），但未找到微信支付公钥文件"
                "（请配置 WECHAT_PAY_PUBLIC_KEY_PATH 或将公钥 PEM 放入 data/certs）", serial
            )
            return None
        if WECHAT_PAY_PUBLIC_KEY_ID and serial != WECHAT_PAY_PUBLIC_KEY_ID:
            logger.warning(
                "回调公钥 ID 与配置不一致（回调=%s 配置=%s），仍按本地公钥验签",
                serial, WECHAT_PAY_PUBLIC_KEY_ID,
            )
        return _load_public_key()

    if not WECHAT_PAY_PLATFORM_CERT_PATH:
        logger.error(
            "报文由平台证书签名（%s），但未配置 WECHAT_PAY_PLATFORM_CERT_PATH；"
            "若本商户号为微信支付公钥模式，请改为配置 WECHAT_PAY_PUBLIC_KEY_PATH", serial
        )
        return None
    cert = _load_platform_cert()
    if serial != cert.serial_number and serial not in _serial_id_variants(cert):
        logger.warning("微信支付回调证书序列号与本地平台证书不匹配: %s", serial)
        return None
    return cert.public_key()


def _serial_id_variants(cert) -> set:
    """返回平台证书序列号的常见书写形式，便于宽松匹配"""
    raw = cert.serial_number
    plain = str(raw)
    upper = f"{raw:X}"
    lower = upper.lower()
    return {plain, upper, lower}


def decrypt_callback_resource(resource: dict) -> dict:
    """使用 APIv3 密钥解密回调 resource（AEAD_AES_256_GCM）"""
    api_v3_key = WECHAT_PAY_API_V3_KEY.encode("utf-8")
    if len(api_v3_key) != 32:
        raise ValueError("APIv3 密钥长度必须为 32 字节")
    aesgcm = AESGCM(api_v3_key)
    plaintext = aesgcm.decrypt(
        resource["nonce"].encode("utf-8"),
        base64.b64decode(resource["ciphertext"]),
        (resource.get("associated_data") or "").encode("utf-8"),
    )
    return json.loads(plaintext.decode("utf-8"))
