"""Numbers for the owner panel and the public «آمار بات» page."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from zamanyar.core.clock import now_tehran, tehran_day
from zamanyar.core.db import Database


@dataclass(frozen=True)
class Snapshot:
    users: int
    groups_present: int
    groups_active: int
    groups_paid: int
    groups_left: int
    new_groups_today: int
    updates_ok_today: int
    updates_failed_today: int
    payments_count: int
    payments_toman: int
    donations_toman: int
    users_blocked: int = 0
    users_new_today: int = 0
    users_new_week: int = 0
    groups_new_week: int = 0
    groups_new_month: int = 0
    groups_name_clock: int = 0
    units_used: int = 0
    updates_ok_week: int = 0
    updates_failed_week: int = 0


@dataclass(frozen=True)
class Period:
    """Income of one time window, in toman."""

    activations: int = 0
    activations_toman: int = 0
    donations: int = 0
    donations_toman: int = 0

    @property
    def total_toman(self) -> int:
        return self.activations_toman + self.donations_toman

    @property
    def count(self) -> int:
        return self.activations + self.donations


@dataclass(frozen=True)
class Revenue:
    today: Period
    yesterday: Period
    week: Period
    month: Period
    total: Period
    daily: list[tuple[str, int]] = field(default_factory=list)       # last 7 Tehran days, oldest first
    average_toman: int = 0
    recent: list[tuple[str, str, int, int | None]] = field(default_factory=list)   # (when, kind, toman, chat_id)

_LOCAL = "date(created_at, '+3 hours', '+30 minutes')"      # Tehran calendar day of a payment


class StatsService:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def snapshot(self) -> Snapshot:
        db = self._db
        day = await db.fetchone("SELECT * FROM daily_stats WHERE day = ?", (tehran_day(),))
        return Snapshot(
            users=await db.scalar("SELECT COUNT(DISTINCT user_id) FROM users"),
            groups_present=await db.scalar("SELECT COUNT(*) FROM groups WHERE left_at IS NULL"),
            groups_active=await db.scalar("SELECT COUNT(*) FROM groups WHERE left_at IS NULL AND clock_enabled = 1"),
            groups_paid=await db.scalar("SELECT COUNT(*) FROM groups WHERE left_at IS NULL AND paid = 1"),
            groups_left=await db.scalar("SELECT COUNT(*) FROM groups WHERE left_at IS NOT NULL"),
            new_groups_today=day["new_groups"] if day else 0,
            updates_ok_today=day["updates_ok"] if day else 0,
            updates_failed_today=day["updates_failed"] if day else 0,
            payments_count=await db.scalar("SELECT COUNT(*) FROM payments WHERE kind = 'activation'"),
            payments_toman=await db.scalar("SELECT COALESCE(SUM(amount_rial), 0) / 10 FROM payments WHERE kind = 'activation'"),
            donations_toman=await db.scalar("SELECT COALESCE(SUM(amount_rial), 0) / 10 FROM payments WHERE kind = 'donation'"),
            users_blocked=await db.scalar("SELECT COUNT(DISTINCT user_id) FROM users WHERE blocked = 1"),
            users_new_today=await db.scalar(
                "SELECT COUNT(*) FROM (SELECT user_id, MIN(first_seen) f FROM users GROUP BY user_id)"
                f" WHERE date(f, '+3 hours', '+30 minutes') = ?", (tehran_day(),)),
            users_new_week=await db.scalar(
                "SELECT COUNT(*) FROM (SELECT user_id, MIN(first_seen) f FROM users GROUP BY user_id)"
                " WHERE date(f, '+3 hours', '+30 minutes') >= ?", (self._ago(6),)),
            groups_new_week=await db.scalar(
                "SELECT COUNT(*) FROM groups WHERE date(registered_at, '+3 hours', '+30 minutes') >= ?", (self._ago(6),)),
            groups_new_month=await db.scalar(
                "SELECT COUNT(*) FROM groups WHERE date(registered_at, '+3 hours', '+30 minutes') >= ?", (self._ago(29),)),
            groups_name_clock=await db.scalar("SELECT COUNT(*) FROM groups WHERE left_at IS NULL AND name_clock = 1"),
            units_used=await db.scalar(
                "SELECT COUNT(*) + COALESCE(SUM(name_clock), 0) FROM groups WHERE left_at IS NULL"),
            updates_ok_week=await db.scalar("SELECT COALESCE(SUM(updates_ok), 0) FROM daily_stats WHERE day >= ?", (self._ago(6),)),
            updates_failed_week=await db.scalar("SELECT COALESCE(SUM(updates_failed), 0) FROM daily_stats WHERE day >= ?", (self._ago(6),)),
        )

    @staticmethod
    def _ago(days: int) -> str:
        return (now_tehran() - timedelta(days=days)).strftime("%Y-%m-%d")

    async def _period(self, where: str, args: tuple = ()) -> Period:
        row = await self._db.fetchone(
            "SELECT COALESCE(SUM(kind='activation'),0) a, COALESCE(SUM(CASE WHEN kind='activation' THEN amount_rial END),0) ar,"
            " COALESCE(SUM(kind='donation'),0) d, COALESCE(SUM(CASE WHEN kind='donation' THEN amount_rial END),0) dr"
            f" FROM payments WHERE {where}", args)
        return Period(row["a"], row["ar"] // 10, row["d"], row["dr"] // 10)

    async def revenue(self) -> Revenue:
        week_start, month_start = self._ago(6), self._ago(29)
        daily_rows = await self._db.fetchall(
            f"SELECT {_LOCAL} AS day, SUM(amount_rial) / 10 AS toman FROM payments WHERE {_LOCAL} >= ? GROUP BY day", (week_start,))
        by_day = {r["day"]: int(r["toman"]) for r in daily_rows}
        days = [self._ago(k) for k in range(6, -1, -1)]
        total = await self._period("1 = 1")
        recent = await self._db.fetchall(
            "SELECT created_at, kind, amount_rial, chat_id FROM payments ORDER BY id DESC LIMIT 5")
        return Revenue(
            today=await self._period(f"{_LOCAL} = ?", (tehran_day(),)),
            yesterday=await self._period(f"{_LOCAL} = ?", (self._ago(1),)),
            week=await self._period(f"{_LOCAL} >= ?", (week_start,)),
            month=await self._period(f"{_LOCAL} >= ?", (month_start,)),
            total=total,
            daily=[(d, by_day.get(d, 0)) for d in days],
            average_toman=total.activations_toman // total.activations if total.activations else 0,
            recent=[(r["created_at"], r["kind"], r["amount_rial"] // 10, r["chat_id"]) for r in recent],
        )
