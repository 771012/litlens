# -*- coding: utf-8 -*-
"""微信支付（Native 扫码支付）路由

接口清单：
- GET  /api/payment/plans                     套餐列表
- POST /api/payment/create-order              创建支付订单（返回 code_url）
- GET  /api/payment/orders                    当前用户订单列表
- GET  /api/payment/orders/{order_id}         订单详情
- POST /api/payment/orders/{order_id}/query   主动查单（微信查单接口）
- POST /api/payment/orders/{order_id}/close   关闭未支付订单
- POST /api/payment/orders/{order_id}/refund  申请退款
- GET  /api/payment/orders/{order_id}/refunds 退款单列表
- POST /api/payment/orders/{order_id}/refunds/{refund_id}/query 查询退款状态
- POST /api/payment/notify                    微信支付/退款回调（验签+解密）
- POST /api/payment/orders/{order_id}/mock-pay 仅 MOCK 模式：模拟支付成功
"""
import asyncio
import json
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from backend.deps import require_auth
from backend.i18n import api_error
from backend.rates import limiter
from src import config
from src.services import database as db
from src.services import alipay as alipay_svc
from src.services import payment as pay
from src.services.data_flow_monitor import data_flow_monitor as dfm

logger = logging.getLogger(__name__)
router = APIRouter()


class CreateOrderRequest(BaseModel):
    plan: str = Field(..., min_length=1, max_length=32)
    period: str = Field(default="", max_length=16)
    description: str = Field(default="", max_length=127)
    channel: str = Field(default="wechat", max_length=16)


class RefundRequest(BaseModel):
    reason: str = Field(default="", max_length=80)


CHANNELS = {"wechat", "alipay"}


def _generate_out_trade_no(user_id: str, prefix: str = "WX") -> str:
    """生成商户订单号：6-32 位，仅数字/字母/_-|*，同一商户号下唯一"""
    ts = str(int(time.time()))
    rand = secrets.token_hex(4)
    suffix = user_id[-4:] if len(user_id) >= 4 else user_id
    return f"{prefix}{ts}{rand}{suffix}"[:32].upper()


def _generate_out_refund_no(user_id: str, prefix: str = "RF") -> str:
    """生成商户退款单号（同一商户号下唯一）"""
    ts = str(int(time.time()))
    rand = secrets.token_hex(4)
    suffix = user_id[-4:] if len(user_id) >= 4 else user_id
    return f"{prefix}{ts}{rand}{suffix}"[:32].upper()


def _get_own_order(request: Request, user: dict, order_id: str) -> dict:
    order = db.get_payment_order(order_id)
    if not order or order["user_id"] != user["id"]:
        raise api_error(request, 404, "订单不存在", "Order not found")
    return order


def _window_start(kind: str) -> str:
    """返回自然日/自然月起点的本地 ISO 时间串（防刷计数用）"""
    now = datetime.now()
    if kind == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    return now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def _enforce_order_quota(request: Request, user: dict) -> None:
    """下单防刷：限制单用户当日创建订单次数，超限返回 429"""
    limit = config.PAYMENT_ORDER_DAILY_LIMIT
    if limit <= 0:
        return
    used = db.count_user_orders_since(user["id"], _window_start("day"))
    if used >= limit:
        dfm.record("payment", "create_order", user_id=user["id"], status="error",
                   detail=f"daily order limit reached: {used}/{limit}")
        raise api_error(
            request, 429,
            f"今日下单次数已达上限（{limit} 次），请明日再试",
            f"Daily order limit reached ({limit}), please try again tomorrow",
        )


def _enforce_refund_quota(request: Request, user: dict) -> None:
    """退款防刷：限制单用户当日与当月退款申请次数，超限返回 429"""
    limits = (
        ("day", config.PAYMENT_REFUND_DAILY_LIMIT, "今日", "Daily"),
        ("month", config.PAYMENT_REFUND_MONTHLY_LIMIT, "本月", "Monthly"),
    )
    for kind, limit, zh_label, en_label in limits:
        if limit <= 0:
            continue
        used = db.count_user_refunds_since(user["id"], _window_start(kind))
        if used >= limit:
            dfm.record("payment", "refund", user_id=user["id"], status="error",
                       detail=f"{kind} refund limit reached: {used}/{limit}")
            raise api_error(
                request, 429,
                f"{zh_label}退款申请已达上限（{limit} 次），请稍后再试",
                f"{en_label} refund limit reached ({limit}), please try again later",
            )


def _ensure_payment_enabled(request: Request) -> None:
    """在线支付未开放时拒绝写操作。

    PAYMENT_ENABLED=0 时（商户号未下来）不应产生真实订单：否则用户看到的
    是一张永远扫不出来的二维码，订单 10 分钟后超时关闭，白跑一次转化。
    统一改为走「申请开通 + 管理员人工审批」。
    """
    if not config.PAYMENT_ENABLED:
        raise api_error(
            request, 503,
            "在线支付尚未开放，请在升级弹窗提交「申请开通」并联系管理员人工开通",
            "Online payment is not available yet. Please submit an activation request "
            "and contact the administrator.",
        )


@router.get("/plans")
async def list_plans(request: Request):
    """可用付费套餐列表。

    ``enabled=False`` 表示在线支付未开放：前端应隐藏「去支付」入口，改展示
    ``contact`` 里的人工开通联系方式。``channels`` / ``plans`` 始终返回，
    这样商户号下来后只需改环境变量，不必改前端代码。
    """
    channels = ["wechat", "alipay"] if config.ALIPAY_ENABLED else ["wechat"]
    plans = []
    for plan_key, plan_cfg in config.PAYMENT_PLANS.items():
        if plan_key == "enterprise" and not config.EXPOSE_ENTERPRISE_PLAN:
            continue
        plans.append({
            "plan": plan_key,
            "name": plan_cfg["name"],
            "periods": [
                {
                    "period": p_key,
                    "name": p_cfg["name"],
                    "price_yuan": p_cfg["price_yuan"],
                    "amount_fen": int(round(p_cfg["price_yuan"] * 100)),
                }
                for p_key, p_cfg in plan_cfg["periods"].items()
            ],
        })
    return {
        "enabled": config.PAYMENT_ENABLED,
        "contact": {
            "wechat_id": config.CONTACT_WECHAT_ID,
            "qr_image": config.CONTACT_QR_IMAGE,
        },
        "channels": channels,
        "plans": plans,
    }


@router.post("/create-order")
@limiter.limit("10/minute")
async def create_order(request: Request, req: CreateOrderRequest):
    """创建支付订单：wechat 走微信 Native、alipay 走支付宝订单码，返回 code_url 供前端生成二维码"""
    user = await require_auth(request)
    _ensure_payment_enabled(request)
    channel = req.channel if req.channel in CHANNELS else "wechat"
    if channel == "alipay" and not config.ALIPAY_ENABLED:
        dfm.record("payment", "create_order", user_id=user["id"], status="error", detail="alipay disabled")
        raise api_error(request, 403, "支付宝支付已关闭，请使用微信支付", "Alipay payment is disabled, please use WeChat Pay")
    plan_cfg = config.PAYMENT_PLANS.get(req.plan)
    period = (req.period or "").strip()
    period_cfg = config.get_plan_period(req.plan, period)
    if not period_cfg and not period:
        # 兼容旧请求：未指定周期时取套餐第一个周期（pro → monthly）
        if plan_cfg and plan_cfg.get("periods"):
            period = next(iter(plan_cfg["periods"]))
            period_cfg = config.get_plan_period(req.plan, period)
    if not plan_cfg or not period_cfg:
        dfm.record("payment", "create_order", user_id=user["id"], status="error",
                   detail=f"invalid plan/period: {req.plan}/{period}")
        raise api_error(request, 400, "无效的套餐或周期", "Invalid plan or period")

    _enforce_order_quota(request, user)

    description = req.description or f'{plan_cfg["name"]} · {period_cfg["name"]}'
    amount_fen = int(round(period_cfg["price_yuan"] * 100))
    months = int(period_cfg["months"])

    prefix = "ALI" if channel == "alipay" else "WX"
    for _ in range(5):
        out_trade_no = _generate_out_trade_no(user["id"], prefix=prefix)
        if not db.get_payment_order_by_out_trade_no(out_trade_no):
            break
    else:
        raise api_error(request, 500, "订单号生成失败，请重试", "Failed to generate order number")

    order = db.create_payment_order(
        user["id"], out_trade_no, description, amount_fen, req.plan,
        time_expire=pay.compute_time_expire(), channel=channel,
        period=period, months=months,
    )

    if channel == "alipay":
        if config.ALIPAY_MOCK:
            # 本地联调：不调用真实支付宝接口，返回模拟 qr 串
            code_url = f"alipay-sandbox://qr/{out_trade_no}/MOCK{int(time.time())}"
            db.update_payment_order(order["id"], code_url=code_url)
        elif alipay_svc.is_configured():
            try:
                resp = alipay_svc.create_qr_order(
                    out_trade_no,
                    alipay_svc.amount_yuan(amount_fen),
                    description,
                    notify_url=config.ALIPAY_NOTIFY_URL,
                    timeout_express=config.ALIPAY_TIMEOUT_EXPRESS,
                )
                db.update_payment_order(order["id"], code_url=resp.get("qr_code", ""))
            except Exception as exc:  # noqa: BLE001
                logger.error("支付宝预下单失败: %s", exc, exc_info=True)
                raise api_error(request, 502, f"支付宝下单失败: {exc}", "Failed to create Alipay order")
        else:
            raise api_error(
                request, 503,
                "支付宝支付尚未配置，请在 .env 填写支付宝参数（或设置 ALIPAY_MOCK=1 本地联调）",
                "Alipay Pay not configured. Fill config in .env (or set ALIPAY_MOCK=1)",
            )
    else:
        if config.WECHAT_PAY_MOCK:
            # 本地联调：不调用真实微信接口，返回模拟 code_url
            code_url = f"weixin://wxpay/bizpayurl?pr=MOCK{int(time.time())}"
            db.update_payment_order(order["id"], code_url=code_url)
        elif pay.is_configured():
            try:
                resp = pay.native_create_order(
                    out_trade_no, description, amount_fen, attach=req.plan
                )
                db.update_payment_order(order["id"], code_url=resp.get("code_url", ""))
            except Exception as exc:  # noqa: BLE001
                logger.error("Native 下单失败: %s", exc, exc_info=True)
                raise api_error(request, 502, f"微信下单失败: {exc}", "Failed to create WeChat order")
        else:
            raise api_error(
                request, 503,
                "微信支付尚未配置，请在 .env 填写商户参数（或设置 WECHAT_PAY_MOCK=1 本地联调）",
                "WeChat Pay not configured. Fill merchant config in .env (or set WECHAT_PAY_MOCK=1)",
            )

    order = db.get_payment_order(order["id"])
    dfm.record("payment", "create_order", user_id=user["id"], detail=out_trade_no,
               meta={"channel": channel, "plan": req.plan, "amount_fen": amount_fen})
    return {"order": order, "code_url": order["code_url"], "amount_yuan": period_cfg["price_yuan"]}


@router.get("/orders")
async def list_orders(request: Request):
    """当前用户支付订单列表（refundable 标记退款资格）"""
    user = await require_auth(request)
    orders = db.list_payment_orders(user["id"])
    for order in orders:
        order["refundable"] = order["status"] == "PAID" and not db.order_has_usage_after(order)
    return {"orders": orders}


@router.get("/orders/{order_id}")
async def get_order(request: Request, order_id: str):
    """订单详情"""
    user = await require_auth(request)
    return {"order": _get_own_order(request, user, order_id)}


@router.post("/orders/{order_id}/query")
async def query_order(request: Request, order_id: str):
    """主动查单：按订单渠道调用微信/支付宝查单接口确认订单状态，成功后同步升级套餐"""
    user = await require_auth(request)
    order = _get_own_order(request, user, order_id)
    channel = order.get("channel", "wechat")

    if channel == "alipay":
        if config.ALIPAY_MOCK or not alipay_svc.is_configured():
            # 本地联调：以本地订单状态模拟支付宝查单
            result = {
                "mock": True,
                "out_trade_no": order["out_trade_no"],
                "trade_status": "TRADE_SUCCESS" if order["status"] == "PAID" else "WAIT_BUYER_PAY",
            }
        else:
            result = alipay_svc.query_order(order["out_trade_no"])
            if result.get("trade_status") in alipay_svc.PAID_STATUSES and order["status"] != "PAID":
                db.mark_payment_order_paid(
                    order["out_trade_no"], result.get("trade_no", ""), ""
                )
        return {"order": db.get_payment_order(order_id), "alipay": result}

    if config.WECHAT_PAY_MOCK or not pay.is_configured():
        # 本地联调：以本地订单状态模拟微信查单
        result = {
            "mock": True,
            "out_trade_no": order["out_trade_no"],
            "trade_state": "SUCCESS" if order["status"] == "PAID" else "NOTPAY",
        }
    else:
        result = pay.query_order(order["out_trade_no"])
        if result.get("trade_state") == "SUCCESS" and order["status"] != "PAID":
            db.mark_payment_order_paid(
                order["out_trade_no"], result.get("transaction_id", ""), ""
            )

    return {"order": db.get_payment_order(order_id), "wechat": result}


@router.post("/orders/{order_id}/close")
async def close_order(request: Request, order_id: str):
    """关闭未支付订单"""
    user = await require_auth(request)
    order = _get_own_order(request, user, order_id)
    if order["status"] == "PAID":
        dfm.record("payment", "close_order", user_id=user["id"], status="error", detail=order_id)
        raise api_error(request, 400, "已支付订单不能关闭", "Paid order cannot be closed")
    channel = order.get("channel", "wechat")

    dfm.record("payment", "close_order", user_id=user["id"], detail=order_id)

    if channel == "alipay":
        if config.ALIPAY_MOCK or not alipay_svc.is_configured():
            db.update_payment_order(order_id, status="CLOSED")
        else:
            try:
                alipay_svc.cancel_order(order["out_trade_no"])
            except Exception as exc:  # noqa: BLE001
                raise api_error(request, 502, f"关闭订单失败: {exc}", "Failed to close order")
            db.update_payment_order(order_id, status="CLOSED")
        return {"order": db.get_payment_order(order_id)}

    if config.WECHAT_PAY_MOCK or not pay.is_configured():
        db.update_payment_order(order_id, status="CLOSED")
    else:
        try:
            pay.close_order(order["out_trade_no"])
        except Exception as exc:  # noqa: BLE001
            raise api_error(request, 502, f"关闭订单失败: {exc}", "Failed to close order")
        db.update_payment_order(order_id, status="CLOSED")

    return {"order": db.get_payment_order(order_id)}


def _mark_refund_unaccepted(refund: dict, reason: str) -> None:
    """渠道未受理退款（请求被拒 / 渠道无此退款单）：置 CLOSED 并记录原因。

    留下 PROCESSING 的幽灵单会让用户永远看到「退款处理中」，也无法重新申请。
    """
    payload = json.dumps({"error": reason}, ensure_ascii=False)
    db.update_refund(refund["id"], status="CLOSED", refund_raw=payload)


def _close_unaccepted_refund(refund: dict, reason: str) -> dict:
    """渠道明确表示退款不成立时收尾：退款单置 CLOSED，已撤销的会员时长还回去"""
    _mark_refund_unaccepted(refund, reason)
    order = db.get_payment_order(refund["order_id"])
    if order and order["status"] == "REFUNDED":
        # 退款没成立，订单仍然有效：把该订单授予的会员时长恢复
        db.restore_order_membership(refund["order_id"], refund["user_id"])
    return db.get_refund(refund["id"]) or refund


@router.post("/orders/{order_id}/refund")
@limiter.limit("5/minute")
async def refund_order(request: Request, order_id: str, req: RefundRequest):
    """对已支付订单申请退款（当前为全额退款）"""
    user = await require_auth(request)
    order = _get_own_order(request, user, order_id)
    # 退款受理即撤销会员（订单转 REFUNDED），处理中退款单的重试属幂等复用，需放行
    pending_refund = next(
        (r for r in db.list_refunds_by_order(order_id) if r["status"] == "PROCESSING"),
        None,
    )
    if order["status"] != "PAID" and not pending_refund:
        dfm.record("payment", "refund", user_id=user["id"], status="error", detail=order_id)
        raise api_error(request, 400, "仅已支付订单可退款", "Only paid orders can be refunded")
    if not pending_refund and db.order_has_usage_after(order):
        dfm.record("payment", "refund", user_id=user["id"], status="error",
                   detail=order_id, meta={"reason": "used"})
        raise api_error(request, 400, "该订单已使用，无法退款", "Order already used, refund not allowed")
    dfm.record("payment", "refund", user_id=user["id"], detail=order_id, meta={"reason": req.reason})

    existing = db.list_refunds_by_order(order_id)
    if any(r["status"] == "SUCCESS" for r in existing):
        raise api_error(request, 400, "该订单已退款，请勿重复操作", "Order already refunded")

    channel = order.get("channel", "wechat")

    # 退款幂等：存在处理中退款单时复用同一 out_refund_no（out_request_no 一致，避免多次退款）
    pending = pending_refund
    if pending:
        refund = db.get_refund(pending["id"])
        out_refund_no = refund["out_refund_no"]
        refund_reason = refund["reason"] or ""
    else:
        _enforce_refund_quota(request, user)
        out_refund_no = _generate_out_refund_no(
            user["id"], prefix="ALIRF" if channel == "alipay" else "RF"
        )
        refund = db.create_refund(order_id, user["id"], out_refund_no, order["amount_fen"], req.reason)
        refund_reason = req.reason or ""

    accepted = True  # 渠道是否受理退款：仅受理才撤销该单会员时长
    if channel == "alipay":
        if config.ALIPAY_MOCK or not alipay_svc.is_configured():
            # 本地联调：直接模拟退款成功
            refund = db.mark_refund_success(out_refund_no, f"MOCK-{out_refund_no}", "")
        else:
            try:
                resp = alipay_svc.refund_order(
                    order["out_trade_no"], out_refund_no,
                    alipay_svc.amount_yuan(order["amount_fen"]),
                    reason=refund_reason,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("支付宝申请退款失败: %s", exc, exc_info=True)
                _mark_refund_unaccepted(refund, str(exc))
                raise api_error(request, 502, f"申请退款失败: {exc}", "Failed to request refund")
            # 退款成功判断：fund_change=Y 视为资金已变更；否则保持 PROCESSING 由查单兜底
            if resp.get("fund_change") == "Y":
                db.mark_refund_success(
                    out_refund_no, resp.get("trade_no", ""),
                    json.dumps(resp, ensure_ascii=False),
                )
            else:
                db.update_refund(refund["id"], status="PROCESSING",
                                 refund_id=resp.get("trade_no", ""))
    else:
        if config.WECHAT_PAY_MOCK or not pay.is_configured():
            # 本地联调：直接模拟退款成功
            refund = db.mark_refund_success(out_refund_no, f"MOCK-{out_refund_no}", "")
        else:
            try:
                resp = pay.refund_order(
                    order["out_trade_no"], out_refund_no, order["amount_fen"],
                    total_fen=order["amount_fen"], reason=refund_reason,
                    notify_url=config.WECHAT_PAY_NOTIFY_URL,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("申请退款失败: %s", exc, exc_info=True)
                _mark_refund_unaccepted(refund, str(exc))
                raise api_error(request, 502, f"申请退款失败: {exc}", "Failed to request refund")
            status = resp.get("status", "PROCESSING")
            refund_raw = json.dumps(resp, ensure_ascii=False)
            if status == "SUCCESS":
                db.mark_refund_success(out_refund_no, resp.get("refund_id", ""), refund_raw)
            elif status == "PROCESSING":
                db.update_refund(refund["id"], status=status, refund_id=resp.get("refund_id", ""))
            else:
                # 渠道未受理（CLOSED/ABNORMAL 等终态）：退款不成立，保留会员时长
                accepted = False
                db.update_refund(refund["id"], status=status, refund_raw=refund_raw)

    # 受理即生效：不等渠道到账，立即撤销该订单授予的会员时长
    if accepted:
        db.revoke_order_membership(order["id"], user["id"])
    return {"refund": db.get_refund(refund["id"]), "order": db.get_payment_order(order_id)}


@router.get("/orders/{order_id}/refunds")
async def list_refunds(request: Request, order_id: str):
    """退款单列表"""
    user = await require_auth(request)
    _get_own_order(request, user, order_id)
    return {"refunds": db.list_refunds_by_order(order_id)}


def _query_channel_refund(refund: dict, order: dict) -> dict:
    """向渠道查退款单并同步本地状态，返回渠道应答。

    渠道报错不再抛给上层：退款单不存在按「未受理」收尾，其他故障返回 error
    字段，让前端与对账任务都能拿到确定的本地状态。
    """
    try:
        if order.get("channel", "wechat") == "alipay":
            result = alipay_svc.refund_query(order["out_trade_no"], refund["out_refund_no"])
            _apply_alipay_refund_result(refund, result)
            return result
        result = pay.query_refund(refund["out_refund_no"])
        _apply_wechat_refund_result(refund, result)
        return result
    except Exception as exc:  # noqa: BLE001
        if pay.is_refund_not_found_error(exc):
            logger.warning("渠道无此退款单，按未受理收尾: %s (%s)", refund["out_refund_no"], exc)
            _close_unaccepted_refund(refund, str(exc))
            return {"error": str(exc), "unaccepted": True}
        logger.warning("退款查单失败，保留原状态待下次对账 %s: %s", refund["out_refund_no"], exc)
        return {"error": str(exc)}


@router.post("/orders/{order_id}/refunds/{refund_id}/query")
async def query_refund(request: Request, order_id: str, refund_id: str):
    """查询退款状态：微信退款处理中，需主动查单确认结果"""
    user = await require_auth(request)
    order = _get_own_order(request, user, order_id)
    refund = db.get_refund(refund_id)
    if not refund or refund["order_id"] != order_id:
        raise api_error(request, 404, "退款单不存在", "Refund not found")

    if order.get("channel", "wechat") == "alipay":
        if config.ALIPAY_MOCK or not alipay_svc.is_configured():
            result = {"mock": True, "out_refund_no": refund["out_refund_no"],
                      "refund_status": "REFUND_SUCCESS" if refund["status"] == "SUCCESS" else refund["status"]}
            return {"refund": db.get_refund(refund_id), "alipay": result}
        result = _query_channel_refund(refund, order)
        return {"refund": db.get_refund(refund_id), "alipay": result}

    if config.WECHAT_PAY_MOCK or not pay.is_configured():
        result = {"mock": True, "out_refund_no": refund["out_refund_no"], "status": refund["status"]}
        return {"refund": db.get_refund(refund_id), "wechat": result}
    result = _query_channel_refund(refund, order)
    return {"refund": db.get_refund(refund_id), "wechat": result}


def _apply_alipay_refund_result(refund: dict, result: dict) -> None:
    """按支付宝查单结果同步退款单状态；成功时由 mark_refund_success 重算会员时长"""
    status = result.get("refund_status", "")
    if status == alipay_svc.REFUND_SUCCESS and refund["status"] != "SUCCESS":
        db.mark_refund_success(
            refund["out_refund_no"], result.get("trade_no", ""),
            json.dumps(result, ensure_ascii=False),
        )
    elif status == "REFUND_CLOSED":
        db.update_refund(refund["id"], status="CLOSED")
        db.restore_order_membership(refund["order_id"], refund["user_id"])


def _apply_wechat_refund_result(refund: dict, result: dict) -> None:
    """按微信查单结果同步退款单状态；成功时由 mark_refund_success 重算会员时长"""
    status = result.get("status")
    if not status:
        return
    if status == "SUCCESS" and refund["status"] != "SUCCESS":
        db.mark_refund_success(
            refund["out_refund_no"], result.get("refund_id", ""),
            json.dumps(result, ensure_ascii=False),
        )
    else:
        db.update_refund(refund["id"], status=status)
        if status in ("ABNORMAL", "CLOSED"):
            db.restore_order_membership(refund["order_id"], refund["user_id"])


def sync_refund_status(refund: dict) -> dict:
    """主动向渠道查单并同步退款状态，返回最新退款单。

    退款到账与本地状态可能不同步（微信退款常为异步受理），
    前端查单与定时对账都走这里；确认成功后由 mark_refund_success 撤销该单会员时长。
    渠道报错不抛出：退款单不存在按「未受理」收尾，其他故障保留原状态等下次对账。
    """
    order = db.get_payment_order(refund["order_id"])
    if not order:
        return refund
    if order.get("channel", "wechat") == "alipay":
        if config.ALIPAY_MOCK or not alipay_svc.is_configured():
            return db.get_refund(refund["id"])
    elif config.WECHAT_PAY_MOCK or not pay.is_configured():
        return db.get_refund(refund["id"])
    _query_channel_refund(refund, order)
    return db.get_refund(refund["id"])


def reconcile_pending_refunds(limit: int = 50) -> int:
    """周期性对账：把仍在 PROCESSING 的退款单向渠道查单确认，返回状态变更笔数

    单笔失败只跳过该笔：一笔坏退款单不能拖垮整个对账循环，否则后面的
    会员状态对账 reconcile_membership 也不会执行。
    """
    changed = 0
    for refund in db.list_pending_refunds(limit):
        try:
            updated = sync_refund_status(refund)
        except Exception:  # noqa: BLE001
            logger.exception("退款对账失败: %s", refund["out_refund_no"])
            continue
        if updated and updated["status"] != refund["status"]:
            changed += 1
    return changed


def reconcile_membership(limit: int = 100) -> int:
    """修复会员漂移：退款单已成功但订单仍为 PAID 的历史数据，撤销该单会员时长。

    退款回调漏处理、或支付回调晚到覆盖退款状态，都会留下这种漂移（用户白拿会员）；
    对账兜底把它改回 REFUNDED 并按剩余有效订单重算套餐，返回修复笔数。
    """
    repaired = 0
    for order in db.list_paid_orders_with_success_refund(limit):
        db.revoke_order_membership(order["id"], order["user_id"])
        repaired += 1
    return repaired


def close_expired_orders() -> int:
    """关闭已超过支付结束时间的 PENDING 订单，返回关闭数量"""
    now_iso = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    closed = 0
    for order in db.list_expired_pending_orders(now_iso):
        channel = order.get("channel", "wechat")
        mock_on = config.WECHAT_PAY_MOCK if channel == "wechat" else config.ALIPAY_MOCK
        configured = pay.is_configured() if channel == "wechat" else alipay_svc.is_configured()
        if mock_on or not configured:
            db.update_payment_order(order["id"], status="CLOSED")
            closed += 1
        else:
            try:
                if channel == "alipay":
                    alipay_svc.cancel_order(order["out_trade_no"])
                else:
                    pay.close_order(order["out_trade_no"])
                db.update_payment_order(order["id"], status="CLOSED")
                closed += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("关闭过期订单失败 %s: %s", order["out_trade_no"], exc)
    return closed


async def payment_cleanup_loop(interval_seconds: int = 60):
    """后台任务：周期性清理超时未支付订单、对账退款与会员状态"""
    while True:
        try:
            await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            break
        # 每一步独立兜错：任何一步失败都不能影响其他对账（尤其是会员状态修复）
        for name, job in (("关闭过期订单", close_expired_orders),
                          ("退款对账", reconcile_pending_refunds),
                          ("会员状态对账", reconcile_membership)):
            try:
                job()
            except Exception:  # noqa: BLE001
                logger.exception("支付订单清理任务异常（%s）", name)


@router.post("/orders/{order_id}/mock-pay")
async def mock_pay(request: Request, order_id: str):
    """仅 MOCK 模式：模拟微信/支付宝支付成功回调，用于本地联调接口完整性"""
    user = await require_auth(request)
    order = _get_own_order(request, user, order_id)
    mock_on = config.WECHAT_PAY_MOCK if order.get("channel", "wechat") == "wechat" else config.ALIPAY_MOCK
    if not mock_on:
        raise api_error(request, 403, "仅 MOCK 模式可用", "Only available in MOCK mode")
    updated = db.mark_payment_order_paid(
        order["out_trade_no"], f"MOCK-{order['out_trade_no']}", ""
    )
    return {"order": updated}


@router.post("/notify")
@limiter.limit("30/minute")
async def wechat_pay_notify(request: Request):
    """微信支付成功回调：验签 → 解密 → 更新订单并升级套餐

    应答规则：验签通过返回 200（无包体）；失败返回 4XX/5XX + {code:"FAIL",message}
    """
    raw_body = await request.body()
    body = raw_body.decode("utf-8")
    try:
        notify = json.loads(body)
        resource = notify.get("resource") or {}
    except Exception:  # noqa: BLE001
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": "报文格式错误"})

    if not config.WECHAT_PAY_MOCK:
        if not (pay.is_configured() and pay.has_callback_verify_key()):
            return JSONResponse(status_code=500, content={"code": "FAIL", "message": "微信支付未配置"})
        verified = pay.verify_callback_signature(
            request.headers.get("Wechatpay-Serial", ""),
            request.headers.get("Wechatpay-Signature", ""),
            request.headers.get("Wechatpay-Timestamp", ""),
            request.headers.get("Wechatpay-Nonce", ""),
            body,
        )
        if not verified:
            return JSONResponse(status_code=400, content={"code": "FAIL", "message": "验签失败"})

    try:
        if config.WECHAT_PAY_MOCK and resource.get("plaintext"):
            transaction = json.loads(resource["plaintext"])
        else:
            transaction = pay.decrypt_callback_resource(resource)
    except Exception as exc:  # noqa: BLE001
        logger.warning("微信支付回调解密失败: %s", exc)
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": "解密失败"})

    event_type = notify.get("event_type", "")

    if event_type.startswith("REFUND."):
        # 退款结果通知：REFUND.SUCCESS / REFUND.ABNORMAL / REFUND.CLOSED
        out_refund_no = transaction.get("out_refund_no", "")
        if not out_refund_no:
            return JSONResponse(status_code=400, content={"code": "FAIL", "message": "缺少 out_refund_no"})
        refund = db.get_refund_by_out_refund_no(out_refund_no)
        if not refund:
            logger.warning("退款回调对应退款单不存在: %s", out_refund_no)
            return JSONResponse(status_code=404, content={"code": "FAIL", "message": "退款单不存在"})
        if event_type == "REFUND.SUCCESS":
            db.mark_refund_success(out_refund_no, transaction.get("refund_id", ""), body)
        elif event_type == "REFUND.ABNORMAL":
            db.update_refund(refund["id"], status="ABNORMAL")
            db.restore_order_membership(refund["order_id"], refund["user_id"])
        elif event_type == "REFUND.CLOSED":
            db.update_refund(refund["id"], status="CLOSED")
            db.restore_order_membership(refund["order_id"], refund["user_id"])
        return Response(status_code=200)

    out_trade_no = transaction.get("out_trade_no", "")
    if not out_trade_no:
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": "缺少 out_trade_no"})

    if transaction.get("trade_state") == "SUCCESS":
        updated = db.mark_payment_order_paid(
            out_trade_no, transaction.get("transaction_id", ""), body
        )
        if not updated:
            logger.warning("回调订单不存在: %s", out_trade_no)
            return JSONResponse(status_code=404, content={"code": "FAIL", "message": "订单不存在"})

    dfm.record("payment", "notify", detail="wechat " + out_trade_no, meta={"event_type": event_type})
    # 验签通过后应答 200 无包体；重复通知保持幂等并持续应答 200
    return Response(status_code=200)


@router.post("/notify/alipay")
@limiter.limit("60/minute")
async def alipay_pay_notify(request: Request):
    """支付宝异步通知：验签 → 校验关键字段 → 更新订单并升级套餐

    应答规则：处理成功返回纯文本 success（仅 7 个字符），失败返回 fail（支付宝会重试）。
    """
    form = await request.form()
    params = {k: v for k, v in form.items()}
    raw = json.dumps(params, ensure_ascii=False)

    if config.ALIPAY_MOCK:
        # 本地联调：跳过真实验签
        out_trade_no = params.get("out_trade_no", "")
        trade_status = params.get("trade_status", "")
    else:
        if not alipay_svc.is_configured():
            return PlainTextResponse("fail", status_code=500)
        if not alipay_svc.verify_notify_signature(params):
            logger.warning("支付宝通知验签失败: %s", params.get("out_trade_no", ""))
            return PlainTextResponse("fail", status_code=400)
        # 关键字段校验：app_id 必须为商户自身
        if params.get("app_id") and params.get("app_id") != config.ALIPAY_APP_ID:
            logger.warning("支付宝通知 app_id 不匹配: %s", params.get("app_id"))
            return PlainTextResponse("fail", status_code=400)
        # 关键字段校验：seller_id 必须为商户自身（配置后强制校验）
        if config.ALIPAY_SELLER_ID and params.get("seller_id") != config.ALIPAY_SELLER_ID:
            logger.warning("支付宝通知 seller_id 不匹配: %s", params.get("seller_id"))
            return PlainTextResponse("fail", status_code=400)
        out_trade_no = params.get("out_trade_no", "")
        trade_status = params.get("trade_status", "")

    if not out_trade_no:
        return PlainTextResponse("fail", status_code=400)

    order = db.get_payment_order_by_out_trade_no(out_trade_no)
    if not order:
        logger.warning("支付宝通知订单不存在: %s", out_trade_no)
        return PlainTextResponse("fail", status_code=404)

    # 仅 TRADE_SUCCESS / TRADE_FINISHED 视为支付成功；金额需与订单一致
    if trade_status in alipay_svc.PAID_STATUSES:
        notified = params.get("total_amount", "")
        if notified and abs(float(notified) - order["amount_fen"] / 100) > 0.001:
            logger.warning("支付宝通知金额不匹配: %s 通知=%s 订单=%s 分", out_trade_no, notified, order["amount_fen"])
            return PlainTextResponse("fail", status_code=400)
        updated = db.mark_payment_order_paid(out_trade_no, params.get("trade_no", ""), raw)
        if not updated:
            logger.warning("支付宝通知订单不存在: %s", out_trade_no)
            return PlainTextResponse("fail", status_code=404)

    # 幂等：重复通知保持返回 success
    dfm.record("payment", "notify", detail="alipay " + out_trade_no, meta={"trade_status": trade_status})
    return PlainTextResponse("success")
