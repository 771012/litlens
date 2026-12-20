# -*- coding: utf-8 -*-
"""时区安全回归：会员到期计算不得依赖宿主机时区。

背景：CI（UTC 主机）暴露了一个本地（+08:00）永远发现不了的 bug——
``mark_payment_order_paid`` 曾用裸 ``datetime.now()``（naive 本地时间）打
``paid_at``，而到期计算按东八区语义解析它。在 +08:00 机器上两个"本地时间"
恰好是同一个钟，测试全绿；在 UTC 机器上 paid_at 被贴上错误的时区标签，
会员到期时间整体偏移 8 小时。

本文件用 monkeypatch 把 ``database.datetime`` 换成「裸 now() 返回 UTC」的
替身，在任何机器上复现 UTC 主机环境。
"""
import datetime as _dt

import pytest

from src.services import database as db
from src.services.payment import add_months, compute_renewed_expire


class _UTCHostDatetime(_dt.datetime):
    """模拟 UTC 宿主机：裸 now() 返回 UTC naive 时间（可传 tz 时行为不变）。"""

    @classmethod
    def now(cls, tz=None):  # noqa: N802 - 与 datetime.now 签名一致
        return _dt.datetime.now(tz) if tz is not None else _dt.datetime.utcnow()


@pytest.fixture
def utc_host(monkeypatch):
    monkeypatch.setattr(db, "datetime", _UTCHostDatetime)


def _pay_legacy_order(user_id: str, trade_no: str) -> dict:
    order = db.create_payment_order(user_id, trade_no, "Pro 版", 1990, "pro")
    db.mark_payment_order_paid(order["out_trade_no"], "T0", "")
    return db.get_payment_order(order["id"])


def test_legacy_order_expiry_matches_paid_at_under_utc_host(
    auth_client, populated_db, utc_host
):
    """UTC 主机上：存量订单 paid_at 与到期时间必须严格自洽（月付 +1 个月）。"""
    user_id = populated_db["user_id"]
    stored = _pay_legacy_order(user_id, "WXTZSIM0001")

    user = db.get_user_by_id(user_id)
    assert user["plan_expires_at"] != ""
    assert user["plan_expires_at"] == add_months(stored["paid_at"], 1)


def test_paid_at_carries_explicit_beijing_offset_under_utc_host(
    auth_client, populated_db, utc_host
):
    """UTC 主机上：paid_at 必须带 +08:00 标签且钟面是真实的北京时间。

    UTC 16:58 = 北京 00:58（次日）。钟面正确意味着后续所有按东八区
    语义解析的地方（_parse_iso / add_months / get_effective_plan）不会偏移。
    """
    from datetime import timedelta, timezone

    user_id = populated_db["user_id"]
    stored = _pay_legacy_order(user_id, "WXTZSIM0002")

    paid = _dt.datetime.fromisoformat(stored["paid_at"])
    assert paid.tzinfo is not None, "paid_at 必须是 aware 时间"
    assert paid.utcoffset() == timezone(timedelta(hours=8)).utcoffset(None)

    now_utc = _dt.datetime.now(timezone.utc)
    # paid 与 now_utc 是两次独立采样，允许 ±5 秒的采样间隔；
    # 关键是差值是「真实时间差」（aware 运算），而不是 8 小时的时区错位。
    assert timedelta(seconds=-5) <= paid - now_utc < timedelta(seconds=5), (
        "paid_at 钟面应等于真实当前时刻（北京时间），而不是宿主机本地钟面"
    )


def test_compute_renewed_expire_uses_injected_now():
    """传入同一个 now 时，到期时间必须与该时刻严格自洽（不受宿主机时区影响）。"""
    from datetime import timezone, timedelta

    tz = timezone(timedelta(hours=8))
    fixed = _dt.datetime(2026, 1, 31, 23, 59, 59, tzinfo=tz)
    out = compute_renewed_expire("", 1, now=fixed)
    # 1 月 31 日 + 1 个月 → 2 月无 31 日，应钳到 2 月 28/29 日
    assert out.startswith("2026-02-28") or out.startswith("2026-02-29")
    assert out.endswith("+08:00")


def test_expiry_rolls_over_month_end():
    """月末顺延钳制：1 月 31 日 + 1 个月落在 2 月末。"""
    assert add_months("2026-01-31T10:00:00+08:00", 1).startswith("2026-02-28")


def test_naive_paid_at_still_interpreted_as_beijing():
    """兼容存量数据：无时区的历史 paid_at 按东八区解释（老数据都是北京时间）。"""
    # 2025-06-01 08:00 北京 = 00:00 UTC；+1 个月钟面不变
    assert add_months("2025-06-01T08:00:00", 1).startswith("2025-07-01T08:00:00")
