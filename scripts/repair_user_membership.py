#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单个用户的会员状态修复（默认只诊断，--fix 才写库）。

场景：用户已退款，但账号仍是 pro、额度也还是 pro 的额度。
根因：会员状态按「有效订单（PAID）」重算，退款回调漏处理或支付回调晚到
都会留下「退款单已成功、订单却仍是 PAID」的漂移，用户因此白拿会员。

只用到发布版已有的数据库接口，可在**未重新构建**的容器里直接跑：

    # 方式一：脚本已在服务器仓库里（git pull 之后）
    sudo docker compose exec app python scripts/repair_user_membership.py --email user@example.com
    sudo docker compose exec app python scripts/repair_user_membership.py --email user@example.com --fix

    # 方式二：把本地脚本内容通过 stdin 送进容器（无需文件）
    sudo docker compose exec -T app python - --email user@example.com --fix < scripts/repair_user_membership.py
"""
import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.services import database as db  # noqa: E402
from src.services import payment as pay  # noqa: E402

try:  # 老镜像可能没有支付宝模块，缺失时只跳过支付宝查单
    from src.services import alipay as alipay_svc  # noqa: E402
except Exception:  # noqa: BLE001
    alipay_svc = None


def _query_channel(order: dict, refund: dict) -> str:
    """向渠道查单，返回渠道侧退款状态（查不到返回空串）"""
    try:
        if order.get("channel", "wechat") == "alipay":
            if alipay_svc is None:
                return ""
            result = alipay_svc.refund_query(order["out_trade_no"], refund["out_refund_no"])
            return "SUCCESS" if result.get("refund_status") == "REFUND_SUCCESS" else result.get("refund_status", "")
        result = pay.query_refund(refund["out_refund_no"])
        return result.get("status", "")
    except Exception as exc:  # noqa: BLE001
        print("   渠道查单失败：%s" % exc)
        return ""


def _revoke_order_membership(order: dict, user_id: str) -> None:
    """撤销该订单授予的会员时长（兼容尚未部署新版的容器）"""
    revoke = getattr(db, "revoke_order_membership", None)
    if revoke:
        revoke(order["id"], user_id)
        return
    now = datetime.now().isoformat()
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE orders SET status = 'REFUNDED', updated_at = ? WHERE id = ?",
            (now, order["id"]),
        )
        db._recompute_user_expiry(conn, user_id, now)
        conn.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="单个用户会员状态修复（默认只读）")
    parser.add_argument("--email", required=True, help="用户邮箱")
    parser.add_argument("--fix", action="store_true", help="执行修复（默认只诊断）")
    args = parser.parse_args()

    user = db.get_user_by_email(args.email)
    if not user:
        print("未找到用户：%s" % args.email)
        return 1

    print("用户 %s (id=%s)" % (args.email, user["id"]))
    print("当前：plan=%s  expires=%s  有效套餐=%s"
          % (user["plan"], user["plan_expires_at"] or "（永久/未设置）",
             db.get_effective_plan(user["id"])))

    fixed = 0
    for order in db.list_payment_orders(user["id"]):
        refunds = db.list_refunds_by_order(order["id"])
        print("订单 %s  状态=%s  套餐=%s  时长=%s月  支付时间=%s  退款=%s"
              % (order["out_trade_no"], order["status"], order.get("plan"),
                 order.get("months") or 0, order.get("paid_at") or "-",
                 [(r["out_refund_no"], r["status"]) for r in refunds] or "无"))
        for refund in refunds:
            if refund["status"] == "SUCCESS" and order["status"] != "REFUNDED":
                print("  [!] 漂移：退款已成功但订单仍是 %s" % order["status"])
                if args.fix:
                    _revoke_order_membership(order, user["id"])
                    fixed += 1
                    print("    已撤销该单会员时长")
            elif refund["status"] == "PROCESSING":
                channel_status = _query_channel(order, refund)
                print("  退款处理中，渠道查单结果：%s" % (channel_status or "未知"))
                if args.fix and channel_status == "SUCCESS":
                    db.mark_refund_success(refund["out_refund_no"], refund["refund_id"] or "", "")
                    fixed += 1
                    print("    渠道已退款成功，已撤销该单会员时长")
                elif args.fix and channel_status in ("ABNORMAL", "CLOSED", "REFUND_CLOSED"):
                    db.update_refund(refund["id"], status=channel_status)

    after = db.get_user_by_id(user["id"])
    print("结果：plan=%s  expires=%s  有效套餐=%s  修复 %d 笔%s"
          % (after["plan"], after["plan_expires_at"] or "（永久/未设置）",
             db.get_effective_plan(user["id"]), fixed,
             "" if args.fix else "（只读模式，加 --fix 执行修复）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
