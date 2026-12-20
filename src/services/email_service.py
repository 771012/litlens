# -*- coding: utf-8 -*-
"""邮件服务 - 双通道发送（LuckyCola / AgentSend）+ 内存存储 + 频率控制"""

import json
import logging
import os
import random
import string
import time
import urllib.parse
import urllib.request
from typing import Optional

from src.services.cola_key_manager import get_cola_key
from src.services.data_flow_monitor import data_flow_monitor

logger = logging.getLogger(__name__)

# ── LuckyCola 配置（从环境变量读取） ────────────────────────────────────────
LUCKYCOLA_APP_KEY = os.getenv("LUCKYCOLA_APP_KEY", "")
LUCKYCOLA_FROM_TITLE = os.getenv("LUCKYCOLA_FROM_TITLE", "AI/ML 论文分析平台")
LUCKYCOLA_API_URL = "https://luckycola.com.cn/tools/customMail"

# SMTP 配置（LuckyCola 需要 SMTP 凭据来发送邮件）
LUCKYCOLA_SMTP_CODE = os.getenv("LUCKYCOLA_SMTP_CODE", "")
LUCKYCOLA_SMTP_EMAIL = os.getenv("LUCKYCOLA_SMTP_EMAIL", "")
LUCKYCOLA_SMTP_TYPE = os.getenv("LUCKYCOLA_SMTP_TYPE", "163")

# ── AgentSend 配置（https://agentsend.io/docs/getting-started） ─────────────
AGENTSEND_API_KEY = os.getenv("AGENTSEND_API_KEY", "")
AGENTSEND_INBOX_ID = os.getenv("AGENTSEND_INBOX_ID", "")   # 可选：预创建的 inbox ID
AGENTSEND_FROM_TITLE = os.getenv("AGENTSEND_FROM_TITLE", "") or LUCKYCOLA_FROM_TITLE
AGENTSEND_API_URL = os.getenv("AGENTSEND_API_URL", "https://api.agentsend.io")
AGENTSEND_FEEDBACK_TO = os.getenv("AGENTSEND_FEEDBACK_TO", "")  # 反馈收件邮箱（缺省用 LuckyCola SMTP 邮箱）

# ── 发送通道选择（luckycola / agentsend / none） ────────────────────────────
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "luckycola").strip().lower()
EMAIL_FALLBACK_PROVIDER = os.getenv("EMAIL_FALLBACK_PROVIDER", "none").strip().lower()

# AgentSend inbox 内存缓存（避免每次发送都重建 inbox）
_agentsend_inbox: dict = {}

# ── 常量 ──────────────────────────────────────────────────────────
CODE_LENGTH = 6
CODE_EXPIRE_SECONDS = 300       # 验证码有效：5 分钟
CODE_COOLDOWN_SECONDS = 60      # 两次发送最短间隔：60 秒
CODE_MAX_PER_HOUR = 5           # 每小时最多发送次数

# ── 内存存储 ──────────────────────────────────────────────────
_code_store: dict = {}
_send_history: dict = {}


def _get_active_cola_key() -> str:
    """获取有效 ColaKey：优先使用动态获取的 key，获取失败时回退静态配置的 key"""
    dynamic_key = get_cola_key()
    if dynamic_key:
        return dynamic_key
    # 动态获取失败时，回退到静态配置的 key
    return LUCKYCOLA_APP_KEY


def generate_code() -> str:
    """生成指定位数的纯数字随机验证码。"""
    return "".join(random.choices(string.digits, k=CODE_LENGTH))


def _cleanup_expired(email: str) -> None:
    """清理超过 1 小时的发送历史记录。"""
    if email not in _send_history:
        return
    cutoff = time.time() - 3600
    _send_history[email] = [
        ts for ts in _send_history[email] if ts > cutoff
    ]
    if not _send_history[email]:
        del _send_history[email]


def check_rate_limit(email: str) -> Optional[str]:
    """
    检查发送频率限制。

    返回：
        None — 允许发送
        str  — 包含拒绝原因的错误信息
    """
    _cleanup_expired(email)
    history = _send_history.get(email, [])
    if history:
        elapsed = time.time() - history[-1]
        if elapsed < CODE_COOLDOWN_SECONDS:
            wait = int(CODE_COOLDOWN_SECONDS - elapsed)
            return f"发送过于频繁，请 {wait} 秒后再重试"
    if len(history) >= CODE_MAX_PER_HOUR:
        return f"每小时最多发送 {CODE_MAX_PER_HOUR} 次数，请稍后再重试"
    return None


def _record_send(email: str, code: str) -> None:
    """将验证码和发送时间写入内存存储。"""
    now = time.time()
    _code_store[email] = {
        "code": code,
        "created_at": now,
        "verified": False,
    }
    _send_history.setdefault(email, []).append(now)


def _build_html(code: str) -> str:
    """构建带有项目配色的 HTML 邮件模板。"""
    return f"""\
<div style="background:#F8F7F4;padding:40px 0;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0"
         style="max-width:480px;margin:0 auto;background:#fff;
                border-radius:12px;overflow:hidden;
                box-shadow:0 2px 12px rgba(0,0,0,.08);">
    <tr>
      <td style="background:#1A1C24;padding:28px 32px;text-align:center;">
        <span style="color:#D4915E;font-size:22px;font-weight:700;">
          {LUCKYCOLA_FROM_TITLE}
        </span>
      </td>
    </tr>
    <tr>
      <td style="padding:32px;">
        <p style="color:#1A1C24;font-size:16px;margin:0 0 20px;">
          您好，正在进行账户注册验证。
        </p>
        <div style="background:#F8F7F4;border-left:4px solid #D4915E;
                    padding:16px 24px;border-radius:6px;text-align:center;
                    margin:0 0 20px;">
          <span style="font-size:32px;font-weight:700;letter-spacing:6px;
                       color:#D4915E;">{code}</span>
        </div>
        <p style="color:#666;font-size:13px;margin:0;">
          该验证码 <strong>{CODE_EXPIRE_SECONDS // 60} 分钟</strong> 内有效。
          如非本人操作，请忽略邮件。
        </p>
      </td>
    </tr>
    <tr>
      <td style="background:#1A1C24;padding:16px 32px;text-align:center;">
        <span style="color:#999;font-size:12px;">
          &copy; {LUCKYCOLA_FROM_TITLE} — 请勿回复邮件
        </span>
      </td>
    </tr>
  </table>
</div>
"""


def _send_via_luckycola(email: str, code: str) -> dict:
    """
    通过 LuckyCola HTTP API 发送验证码邮件。

    返回：
        {"success": bool, "message": str}
    """
    subject = f"您的注册验证码：{code}"
    html_content = _build_html(code)

    params = {
        "tomail": email,
        "subject": subject,
        "content": html_content,
        "fromTitle": LUCKYCOLA_FROM_TITLE,
        "ColaKey": _get_active_cola_key(),
    }
    if LUCKYCOLA_SMTP_CODE and LUCKYCOLA_SMTP_EMAIL:
        params["smtpCode"] = LUCKYCOLA_SMTP_CODE
        params["smtpEmail"] = LUCKYCOLA_SMTP_EMAIL
        params["smtpCodeType"] = LUCKYCOLA_SMTP_TYPE

    payload = urllib.parse.urlencode(params).encode("utf-8")

    req = urllib.request.Request(
        LUCKYCOLA_API_URL,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except Exception as exc:
        logger.exception("LuckyCola API 请求失败: %s", exc)
        return {
            "success": False,
            "message": "邮件发送失败，请稍后重试或联系管理员",
        }

    try:
        result = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        result = body

    if status == 200:
        if isinstance(result, dict):
            code = result.get("code")
            if code is not None and code != 0 and code != 200:
                msg = result.get("msg") or result.get("message") or str(result)
                logger.warning(
                    "LuckyCola API 返回 200 但业务失败: code=%s msg=%s",
                    code, msg,
                )
                return {
                    "success": False,
                    "message": f"邮件发送失败: {msg}",
                }
        logger.info("验证码邮件已通过 LuckyCola 发送至 %s", email)
        return {"success": True, "message": "验证码已发送，请查收邮箱"}

    logger.warning(
        "LuckyCola API 返回非 200 状态: status=%s body=%s", status, body
    )
    return {
        "success": False,
        "message": "邮件发送失败，请稍后重试或联系管理员",
    }


def _ensure_agentsend_inbox() -> dict:
    """获取 AgentSend 发件箱：优先使用配置的 ID，否则自动创建并缓存。"""
    global _agentsend_inbox
    if AGENTSEND_INBOX_ID:
        return {"success": True, "id": AGENTSEND_INBOX_ID}
    if _agentsend_inbox.get("id"):
        return {"success": True, **_agentsend_inbox}

    payload = json.dumps({"displayName": AGENTSEND_FROM_TITLE}).encode("utf-8")
    req = urllib.request.Request(
        f"{AGENTSEND_API_URL}/inboxes",
        data=payload,
        method="POST",
        headers={"x-api-key": AGENTSEND_API_KEY, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except Exception as exc:
        logger.exception("AgentSend 创建 inbox 失败: %s", exc)
        return {"success": False, "message": "邮件发送失败，请稍后重试或联系管理员"}

    try:
        result = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        result = {}

    if status != 201 or not result.get("id"):
        msg = result.get("error") or result.get("message") or body
        logger.warning("AgentSend 创建 inbox 失败: status=%s msg=%s", status, msg)
        return {"success": False, "message": f"邮件发送失败: {msg}"}

    _agentsend_inbox = {"id": result["id"], "address": result.get("address", "")}
    logger.info("AgentSend 已创建 inbox: %s", _agentsend_inbox["address"])
    return {"success": True, **_agentsend_inbox}


def _agentsend_post(to, subject, body_html, success_message="邮件发送成功") -> dict:
    """通过 AgentSend API 发送邮件，返回 {"success": bool, "message": str}。"""
    inbox = _ensure_agentsend_inbox()
    if not inbox["success"]:
        return inbox

    payload = json.dumps({
        "to": [to] if isinstance(to, str) else list(to),
        "subject": subject,
        "bodyHtml": body_html,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{AGENTSEND_API_URL}/inboxes/{inbox['id']}/messages",
        data=payload,
        method="POST",
        headers={"x-api-key": AGENTSEND_API_KEY, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except Exception as exc:
        logger.exception("AgentSend 发送邮件失败: %s", exc)
        return {"success": False, "message": "邮件发送失败，请稍后重试或联系管理员"}

    if status == 202:
        logger.info("邮件已通过 AgentSend 发送: to=%s", to)
        return {"success": True, "message": success_message}

    try:
        result = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        result = {}
    msg = result.get("error") or result.get("message") or body
    logger.warning("AgentSend 发送邮件失败: status=%s msg=%s", status, msg)
    return {"success": False, "message": f"邮件发送失败: {msg}"}


def _send_via_agentsend(email: str, code: str) -> dict:
    """通过 AgentSend 发送验证码邮件。"""
    subject = f"您的注册验证码：{code}"
    return _agentsend_post(
        to=[email],
        subject=subject,
        body_html=_build_html(code),
        success_message="验证码已发送，请查收邮箱",
    )


def _send_feedback_via_agentsend(subject: str, html: str) -> dict:
    """通过 AgentSend 发送反馈邮件到管理员邮箱。"""
    to = AGENTSEND_FEEDBACK_TO or LUCKYCOLA_SMTP_EMAIL
    if not to:
        logger.warning("[开发模式] 未配置反馈收件邮箱，反馈仅记录日志")
        data_flow_monitor.record("email", "send_feedback", detail="dev_mode feedback")
        return {"success": True, "message": "反馈已提交"}
    return _agentsend_post(
        to=[to],
        subject=subject,
        body_html=html,
        success_message="反馈已提交，感谢您的建议！",
    )


def _sender_order() -> list:
    """返回主/备通道名列表（去重、忽略 none）。"""
    order = []
    for name in (EMAIL_PROVIDER, EMAIL_FALLBACK_PROVIDER):
        name = (name or "none").strip().lower()
        if name != "none" and name not in order:
            order.append(name)
    return order


def _available_senders() -> list:
    """验证码邮件的可用发送器列表（主通道在前）。"""
    senders = []
    for name in _sender_order():
        if name == "luckycola" and LUCKYCOLA_APP_KEY:
            senders.append(("luckycola", _send_via_luckycola))
        elif name == "agentsend" and AGENTSEND_API_KEY:
            senders.append(("agentsend", _send_via_agentsend))
    return senders


def _available_feedback_senders() -> list:
    """反馈邮件的可用发送器列表（主通道在前）。"""
    senders = []
    for name in _sender_order():
        if name == "luckycola" and (LUCKYCOLA_APP_KEY or LUCKYCOLA_SMTP_EMAIL):
            senders.append(("luckycola", _send_feedback_via_luckycola))
        elif name == "agentsend" and AGENTSEND_API_KEY:
            senders.append(("agentsend", _send_feedback_via_agentsend))
    return senders


def send_verification_code(email: str) -> dict:
    """
    主入口：校验频率 → 生成验证码 → 按通道发送（失败自动回退备用通道）→ 记录。

    返回：
        {"success": bool, "message": str}
    """
    # 1. 频率限制
    limit_err = check_rate_limit(email)
    if limit_err:
        data_flow_monitor.record("email", "send_code", status="error", detail=limit_err)
        return {"success": False, "message": limit_err}

    # 2. 生成验证码
    code = generate_code()

    # 3. 发送邮件（多通道依次尝试）
    senders = _available_senders()
    if not senders:
        # 开发模式：未配置任何通道，验证码仅打印到控制台
        logger.warning(
            "[开发模式] 未配置邮件通道，验证码已打印到控制台 — %s: %s",
            email,
            code,
        )
        print(f"[DEV] 验证码 -> {email}: {code}")
    else:
        last_result = None
        for name, sender in senders:
            result = sender(email, code)
            if result["success"]:
                _record_send(email, code)
                data_flow_monitor.record("email", "send_code", detail=f"to={email} via={name}")
                return {"success": True, "message": result.get("message", "验证码已发送，请查收邮箱")}
            logger.warning("邮件通道 %s 发送失败: %s", name, result.get("message"))
            last_result = result
        data_flow_monitor.record("email", "send_code", status="error", detail=last_result.get("message", ""))
        return last_result

    # 4. 开发模式同样记录发送（与历史行为一致）
    _record_send(email, code)
    data_flow_monitor.record("email", "send_code", detail="to=" + email)
    return {"success": True, "message": "验证码已发送，请查收邮箱"}


def verify_code(email: str, code: str) -> bool:
    """
    校验验证码是否正确且未过期。

    返回：
        True  — 验证码匹配且有效，已标记为 verified
        False — 验证码不正确、过期或不存在
    """
    record = _code_store.get(email)
    if not record:
        return False

    if time.time() - record["created_at"] > CODE_EXPIRE_SECONDS:
        logger.info("验证码已过期: %s", email)
        del _code_store[email]
        return False

    if record["code"] != code:
        logger.info("验证码不匹配: %s", email)
        return False

    record["verified"] = True
    logger.info("验证码校验通过: %s", email)
    return True


def consume_verification(email: str) -> bool:
    """
    消费已验证的验证码记录（注册流程调用）。

    返回：
        True  — 已验证且已消费
        False — 未找到记录或尚未验证
    """
    record = _code_store.get(email)
    if not record:
        return False

    if not record["verified"]:
        return False

    del _code_store[email]
    logger.info("验证码记录已消费: %s", email)
    return True


def _send_feedback_via_luckycola(subject: str, html: str) -> dict:
    """通过 LuckyCola 发送反馈邮件到管理员邮箱。"""
    if not LUCKYCOLA_SMTP_EMAIL:
        logger.warning("[开发模式] 未配置收件邮箱，反馈仅记录日志")
        data_flow_monitor.record("email", "send_feedback", detail="dev_mode feedback")
        return {"success": True, "message": "反馈已提交"}

    # Send to admin email (LUCKYCOLA_SMTP_EMAIL)
    params = {
        "tomail": LUCKYCOLA_SMTP_EMAIL,
        "subject": subject,
        "content": html,
        "fromTitle": f"{LUCKYCOLA_FROM_TITLE} 反馈",
        "ColaKey": _get_active_cola_key(),
    }
    if LUCKYCOLA_SMTP_CODE and LUCKYCOLA_SMTP_EMAIL:
        params["smtpCode"] = LUCKYCOLA_SMTP_CODE
        params["smtpEmail"] = LUCKYCOLA_SMTP_EMAIL
        params["smtpCodeType"] = LUCKYCOLA_SMTP_TYPE

    payload = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(
        LUCKYCOLA_API_URL,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        logger.exception("反馈邮件发送失败: %s", exc)
        data_flow_monitor.record("email", "send_feedback", status="error", detail=str(exc))
        return {"success": False, "message": "反馈发送失败，请稍后重试"}

    try:
        result = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        result = body

    if isinstance(result, dict):
        code = result.get("code")
        if code is not None and code != 0 and code != 200:
            msg = result.get("msg") or str(result)
            logger.warning("反馈邮件业务失败: code=%s msg=%s", code, msg)
            data_flow_monitor.record("email", "send_feedback", status="error", detail=msg)
            return {"success": False, "message": f"反馈发送失败: {msg}"}

    logger.info("反馈邮件已发送至 %s", LUCKYCOLA_SMTP_EMAIL)
    data_flow_monitor.record("email", "send_feedback", detail="to=" + str(LUCKYCOLA_SMTP_EMAIL))
    return {"success": True, "message": "反馈已提交，感谢您的建议！"}


def send_feedback_email(feedback_type: str, feedback_text: str, user_email: str = "") -> dict:
    """
    Send user feedback as an email to the admin mailbox.
    """
    type_labels = {
        "feature": "功能建议",
        "bug": "Bug 报告",
        "question": "使用问题",
        "other": "其他",
    }
    type_name = type_labels.get(feedback_type, feedback_type)

    subject = f"[用户反馈] {type_name}"

    html = f"""\
<div style="background:#F8F7F4;padding:40px 0;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0"
         style="max-width:520px;margin:0 auto;background:#fff;
                border-radius:12px;overflow:hidden;
                box-shadow:0 2px 12px rgba(0,0,0,.08);">
    <tr>
      <td style="background:#1A1C24;padding:24px 32px;">
        <span style="color:#D4915E;font-size:18px;font-weight:700;">
          用户反馈 — {type_name}
        </span>
      </td>
    </tr>
    <tr>
      <td style="padding:32px;">
        <p style="color:#999;font-size:13px;margin:0 0 8px;">
          反馈用户：{user_email or '匿名用户'}
        </p>
        <p style="color:#999;font-size:13px;margin:0 0 20px;">
          反馈时间：{time.strftime('%Y-%m-%d %H:%M:%S')}
        </p>
        <div style="background:#F8F7F4;border-left:4px solid #D4915E;
                    padding:16px 24px;border-radius:6px;
                    margin:0 0 20px;">
          <p style="color:#333;font-size:14px;line-height:1.8;margin:0;
                    white-space:pre-wrap;word-break:break-word;">
{_escape_html(feedback_text)}
          </p>
        </div>
      </td>
    </tr>
    <tr>
      <td style="background:#1A1C24;padding:14px 32px;text-align:center;">
        <span style="color:#999;font-size:12px;">
          &copy; {LUCKYCOLA_FROM_TITLE} — 系统自动发送
        </span>
      </td>
    </tr>
  </table>
</div>
"""

    # 按通道依次发送，优先主通道，失败回退备用通道
    senders = _available_feedback_senders()
    if not senders:
        logger.warning("[开发模式] 未配置邮件通道，反馈仅记录日志")
        print(f"[DEV] 反馈 -> 类型:{type_name} 用户:{user_email} 内容:{feedback_text}")
        data_flow_monitor.record("email", "send_feedback", detail="dev_mode feedback")
        return {"success": True, "message": "反馈已提交"}

    last_result = None
    for name, sender in senders:
        result = sender(subject, html)
        if result["success"]:
            return result
        logger.warning("邮件通道 %s 发送反馈失败: %s", name, result.get("message"))
        last_result = result
    return last_result


def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")