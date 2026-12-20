#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会员状态体检与修复（运维用，默认只读，--fix 才写库）。

排查场景：用户已退款，但账号仍是 pro、额度也还是 pro 的额度。
根因通常是「退款单已成功，订单却还是 PAID」——退款回调漏处理，
或支付回调晚到把订单改回了 PAID，用户因此白拿会员。

用法（服务器项目根目录，容器内执行）：
    sudo docker compose exec app python scripts/membership_doctor.py --email user@example.com
    sudo docker compose exec app python scripts/membership_doctor.py --email user@example.com --fix
    sudo docker compose exec app python scripts/membership_doctor.py --email user@example.com --revoke-legacy
    sudo docker compose exec app python scripts/membership_doctor.py --all
    sudo docker compose exec app python scripts/membership_doctor.py --all --fix
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.services import database as db  # noqa: E402
from src.services.payment import resolve_order_months  # noqa: E402


def _fmt_money(fen) -> str:
    return "%.2f" % (int(fen or 0) / 100)


def _drifted_orders(user_id: str) -> list[dict]:
    """退款单已成功但订单仍是 PAID 的订单（用户白拿会员）"""
    return [
        order for order in db.list_payment_orders(user_id)
        if order["status"] == "PAID" and db.order_has_success_refund(order["id"])
    ]


def _legacy_orders(user_id: str) -> list[dict]:
    """设计月费/年费之前的存量订单：无 period 且时长 0 月（旧版本不写这两列）"""
    return [
        order for order in db.list_payment_orders(user_id)
        if order["status"] == "PAID" and int(order.get("months") or 0) == 0
        and not (order.get("period") or "")
    ]


def _print_user(user: dict) -> list[dict]:
    user_id = user["id"]
    effective = db.get_effective_plan(user_id)
    print("用户 %s (id=%s)" % (user.get("email") or user.get("username"), user_id))
    print("  套餐字段: %s  到期时间: %s  有效套餐: %s"
          % (user.get("plan"), user.get("plan_expires_at") or "（永久/未设置）", effective))

    orders = db.list_payment_orders(user_id)
    if not orders:
        print("  订单: 无")
    for order in orders:
        print("  订单 %s  状态=%s  套餐=%s  周期=%s  时长=%s月  金额=¥%s  支付时间=%s"
              % (order["out_trade_no"], order["status"], order.get("plan"),
                 order.get("period") or "-", order.get("months") or 0,
                 _fmt_money(order.get("amount_fen")), order.get("paid_at") or "-"))
        for refund in db.list_refunds_by_order(order["id"]):
            print("      退款 %s  状态=%s  金额=¥%s  创建时间=%s"
                  % (refund["out_refund_no"], refund["status"],
                     _fmt_money(refund.get("refund_fen")), refund.get("created_at") or "-"))

    legacy = _legacy_orders(user_id)
    if legacy:
        print("  [!] 有 %d 笔设计月费/年费之前的存量订单：按套餐周期（月）计，自支付时间起算；"
              "确认作废可加 --revoke-legacy" % len(legacy))
    permanent = [o for o in orders
                 if o["status"] == "PAID" and resolve_order_months(o) == 0]
    if permanent:
        print("  [!] 有 %d 笔一次性套餐订单（如企业版）：按永久会员计算，"
              "退款其他订单后账号仍会保持 pro" % len(permanent))

    drifted = _drifted_orders(user_id)
    if drifted:
        print("  [!] 漂移 %d 笔：退款已成功但订单仍是 PAID，会员被白拿" % len(drifted))
    return drifted


def _fix_user(user: dict, drifted: list[dict]) -> None:
    for order in drifted:
        db.revoke_order_membership(order["id"], user["id"])
        print("  已修复：订单 %s 置为 REFUNDED" % order["out_trade_no"])
    db.recompute_user_membership(user["id"])
    after = db.get_user_by_id(user["id"])
    print("  修复后套餐字段: %s  到期时间: %s  有效套餐: %s"
          % (after.get("plan"), after.get("plan_expires_at") or "（永久/未设置）",
             db.get_effective_plan(user["id"])))


def _revoke_legacy(user: dict, legacy: list[dict]) -> None:
    """作废存量一次性订单的会员时长（只改会员，不退钱）：确认要取消历史会员时使用"""
    for order in legacy:
        db.revoke_order_membership(order["id"], user["id"])
        print("  已作废存量订单 %s（金额未退，仅取消会员时长）" % order["out_trade_no"])
    db.recompute_user_membership(user["id"])
    after = db.get_user_by_id(user["id"])
    print("  处理后套餐字段: %s  到期时间: %s  有效套餐: %s"
          % (after.get("plan"), after.get("plan_expires_at") or "（永久/未设置）",
             db.get_effective_plan(user["id"])))


def _resolve_users(args) -> list[dict]:
    if args.all:
        return db.admin_get_all_users()
    if args.user_id:
        user = db.get_user_by_id(args.user_id)
        return [user] if user else []
    if args.email:
        user = db.get_user_by_email(args.email)
        return [user] if user else []
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="会员状态体检与修复（默认只读）")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--email", help="按邮箱定位用户")
    group.add_argument("--user-id", help="按用户 ID 定位用户")
    group.add_argument("--all", action="store_true", help="扫描全部用户")
    parser.add_argument("--fix", action="store_true", help="执行修复（默认只诊断）")
    parser.add_argument("--revoke-legacy", action="store_true",
                        help="作废设计月费/年费之前的存量订单会员时长（不退钱）")
    parser.add_argument("--verbose", action="store_true", help="--all 时也打印正常用户")
    args = parser.parse_args()

    users = _resolve_users(args)
    if not users:
        print("未找到用户")
        return 1

    checked = 0
    drifted_users = 0
    for user in users:
        drifted = _print_user(user)
        checked += 1
        legacy = _legacy_orders(user["id"])
        if args.revoke_legacy and legacy:
            _revoke_legacy(user, legacy)
            legacy = []
        if not drifted and not legacy and not args.verbose:
            if not args.all:
                continue
            print()
            continue
        if drifted:
            drifted_users += 1
            if args.fix:
                _fix_user(user, drifted)
            else:
                print("  （只读模式，加 --fix 执行修复）")
        print()

    if args.fix:
        summary = "已修复"
    elif args.revoke_legacy:
        summary = "已作废存量订单会员时长（漂移未改）"
    else:
        summary = "未修改任何数据"
    print("检查用户 %d 个，发现漂移 %d 个；%s" % (checked, drifted_users, summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
