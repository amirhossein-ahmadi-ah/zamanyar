"""Persistence for bots, groups and users."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from zamanyar.core.clock import tehran_day, utc_iso
from zamanyar.core.db import Database


@dataclass(frozen=True)
class BotRow:
    bot_id: int
    username: str
    title: str
    token: str
    is_main: bool
    is_enabled: bool
    capacity: int

    @classmethod
    def of(cls, r: sqlite3.Row) -> "BotRow":
        return cls(r["bot_id"], r["username"], r["title"], r["token"], bool(r["is_main"]), bool(r["is_enabled"]), r["capacity"])


@dataclass(frozen=True)
class GroupRow:
    chat_id: int
    bot_id: int
    title: str
    clock_enabled: bool
    template: str | None
    time_style: str
    paid: bool
    left: bool
    last_hash: str | None
    fail_count: int
    notified: bool
    updates_ok: int
    updates_failed: int
    last_update_at: str | None
    registered_at: str
    name_clock: bool = False
    base_title: str | None = None
    title_template: str | None = None
    last_title: str | None = None

    @property
    def units(self) -> int:
        """Capacity units this group uses: 1, or 2 while the name clock is on (two API calls per minute)."""
        return 2 if self.name_clock else 1

    @classmethod
    def of(cls, r: sqlite3.Row) -> "GroupRow":
        return cls(r["chat_id"], r["bot_id"], r["title"], bool(r["clock_enabled"]), r["template"], r["time_style"],
                   bool(r["paid"]), r["left_at"] is not None, r["last_hash"], r["fail_count"], bool(r["notified"]),
                   r["updates_ok"], r["updates_failed"], r["last_update_at"], r["registered_at"],
                   bool(r["name_clock"]), r["base_title"], r["title_template"], r["last_title"])


class BotRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(self, bot_id: int, *, username: str, title: str, token: str, is_main: bool, capacity: int) -> None:
        await self._db.execute(
            """INSERT INTO bots(bot_id, username, title, token, is_main, capacity, added_at) VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(bot_id) DO UPDATE SET username=excluded.username, title=excluded.title,
               token=CASE WHEN excluded.token != '' THEN excluded.token ELSE bots.token END, is_enabled=1""",
            (bot_id, username, title, token, int(is_main), capacity, utc_iso()))

    async def get(self, bot_id: int) -> BotRow | None:
        r = await self._db.fetchone("SELECT * FROM bots WHERE bot_id = ?", (bot_id,))
        return BotRow.of(r) if r else None

    async def all(self) -> list[BotRow]:
        return [BotRow.of(r) for r in await self._db.fetchall("SELECT * FROM bots ORDER BY is_main DESC, added_at")]

    async def extras(self) -> list[BotRow]:
        return [BotRow.of(r) for r in await self._db.fetchall(
            "SELECT * FROM bots WHERE is_main = 0 AND is_enabled = 1 ORDER BY added_at")]

    async def set_capacity(self, bot_id: int, capacity: int) -> None:
        await self._db.execute("UPDATE bots SET capacity = ? WHERE bot_id = ?", (capacity, bot_id))

    async def delete(self, bot_id: int) -> None:
        await self._db.execute("DELETE FROM bots WHERE bot_id = ? AND is_main = 0", (bot_id,))

    async def used(self, bot_id: int) -> int:
        """Capacity units in use: one per group, plus one more for every group whose NAME also shows the time."""
        return await self._db.scalar(
            "SELECT COUNT(*) + COALESCE(SUM(name_clock), 0) FROM groups WHERE bot_id = ? AND left_at IS NULL", (bot_id,))


class GroupRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, chat_id: int) -> GroupRow | None:
        r = await self._db.fetchone("SELECT * FROM groups WHERE chat_id = ?", (chat_id,))
        return GroupRow.of(r) if r else None

    async def register(self, chat_id: int, bot_id: int, title: str) -> GroupRow:
        """Create the group, or revive it (settings and payment are kept when the bot comes back)."""
        existing = await self.get(chat_id)
        if existing is None:
            await self._db.execute(
                "INSERT INTO groups(chat_id, bot_id, title, clock_enabled, registered_at) VALUES(?,?,?,0,?)",   # a new group starts OFF
                (chat_id, bot_id, title, utc_iso()))
            await self._bump_daily("new_groups", 1)
        else:
            await self._db.execute(
                "UPDATE groups SET bot_id=?, title=?, left_at=NULL, fail_count=0, notified=0, last_hash=NULL WHERE chat_id=?",
                (bot_id, title, chat_id))
        group = await self.get(chat_id)
        assert group is not None
        return group

    async def mark_left(self, chat_id: int) -> None:
        await self._db.execute("UPDATE groups SET left_at = ? WHERE chat_id = ? AND left_at IS NULL", (utc_iso(), chat_id))

    async def set_title(self, chat_id: int, title: str) -> None:
        await self._db.execute("UPDATE groups SET title = ? WHERE chat_id = ? AND title != ?", (title, chat_id, title))

    async def set_enabled(self, chat_id: int, value: bool) -> None:
        await self._db.execute("UPDATE groups SET clock_enabled=?, last_hash=NULL WHERE chat_id=?", (int(value), chat_id))

    async def set_template(self, chat_id: int, template: str | None) -> None:
        await self._db.execute("UPDATE groups SET template=?, last_hash=NULL WHERE chat_id=?", (template, chat_id))

    async def set_style(self, chat_id: int, style: str) -> None:
        await self._db.execute("UPDATE groups SET time_style=?, last_hash=NULL WHERE chat_id=?", (style, chat_id))

    async def set_name_clock(self, chat_id: int, on: bool, base_title: str | None = None) -> None:
        await self._db.execute(
            "UPDATE groups SET name_clock=?, base_title=COALESCE(?, base_title), last_title=NULL WHERE chat_id=?",
            (int(on), base_title, chat_id))

    async def set_base_title(self, chat_id: int, base: str) -> None:
        await self._db.execute("UPDATE groups SET base_title=? WHERE chat_id=?", (base, chat_id))

    async def set_title_template(self, chat_id: int, template: str | None) -> None:
        await self._db.execute("UPDATE groups SET title_template=? WHERE chat_id=?", (template, chat_id))

    async def record_title(self, chat_id: int, title: str) -> None:
        await self._db.execute("UPDATE groups SET last_title=? WHERE chat_id=?", (title, chat_id))

    async def set_paid(self, chat_id: int, payer_id: int | None) -> None:
        await self._db.execute("UPDATE groups SET paid=1, paid_at=?, payer_id=? WHERE chat_id=?", (utc_iso(), payer_id, chat_id))

    # -- who opened which panel -------------------------------------------------------------------------------------
    async def open_panel(self, chat_id: int, message_id: int, opener_id: int) -> None:
        await self._db.execute("DELETE FROM panels WHERE created_at < datetime('now', '-30 days')")
        await self._db.execute("INSERT OR REPLACE INTO panels(chat_id, message_id, opener_id, created_at) VALUES(?,?,?,datetime('now'))",
                               (chat_id, message_id, opener_id))

    async def panel_opener(self, chat_id: int, message_id: int) -> int | None:
        """The user who opened that panel message (``None`` for panels from before this was recorded)."""
        value = await self._db.scalar("SELECT opener_id FROM panels WHERE chat_id=? AND message_id=?", (chat_id, message_id), None)
        return int(value) if value is not None else None

    async def close_panel(self, chat_id: int, message_id: int) -> None:
        await self._db.execute("DELETE FROM panels WHERE chat_id=? AND message_id=?", (chat_id, message_id))

    async def clear_paid(self, chat_id: int) -> None:
        await self._db.execute("UPDATE groups SET paid=0, paid_at=NULL, payer_id=NULL WHERE chat_id=?", (chat_id,))

    # -- the ticker --------------------------------------------------------------------------------------------------
    async def due(self, bot_id: int, *, free_mode: bool) -> list[GroupRow]:
        sql = "SELECT * FROM groups WHERE bot_id=? AND left_at IS NULL AND (clock_enabled=1 OR name_clock=1)"
        if not free_mode:
            sql += " AND paid=1"
        return [GroupRow.of(r) for r in await self._db.fetchall(sql + " ORDER BY last_update_at", (bot_id,))]

    async def record_ok(self, chat_id: int, text_hash: str) -> None:
        await self._db.execute(
            "UPDATE groups SET last_hash=?, last_update_at=?, fail_count=0, notified=0, updates_ok=updates_ok+1 WHERE chat_id=?",
            (text_hash, utc_iso(), chat_id))

    async def record_failure(self, chat_id: int) -> int:
        await self._db.execute(
            "UPDATE groups SET fail_count=fail_count+1, updates_failed=updates_failed+1 WHERE chat_id=?", (chat_id,))
        return await self._db.scalar("SELECT fail_count FROM groups WHERE chat_id=?", (chat_id,))

    async def mark_notified(self, chat_id: int) -> None:
        await self._db.execute("UPDATE groups SET notified=1 WHERE chat_id=?", (chat_id,))

    async def _bump_daily(self, column: str, n: int) -> None:
        assert column in {"updates_ok", "updates_failed", "new_groups"}
        await self._db.execute(
            f"INSERT INTO daily_stats(day, {column}) VALUES(?, ?) ON CONFLICT(day) DO UPDATE SET {column} = {column} + excluded.{column}",
            (tehran_day(), n))

    async def bump_daily(self, ok: int, failed: int) -> None:
        if ok:
            await self._bump_daily("updates_ok", ok)
        if failed:
            await self._bump_daily("updates_failed", failed)

    async def page(self, offset: int, limit: int) -> list[GroupRow]:
        return [GroupRow.of(r) for r in await self._db.fetchall(
            "SELECT * FROM groups WHERE left_at IS NULL ORDER BY registered_at DESC LIMIT ? OFFSET ?", (limit, offset))]

    async def count_present(self) -> int:
        return await self._db.scalar("SELECT COUNT(*) FROM groups WHERE left_at IS NULL")


class UserRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def touch(self, user_id: int, bot_id: int, name: str) -> None:
        now = utc_iso()
        await self._db.execute(
            """INSERT INTO users(user_id, bot_id, name, first_seen, last_seen) VALUES(?,?,?,?,?)
               ON CONFLICT(user_id, bot_id) DO UPDATE SET name=excluded.name, last_seen=excluded.last_seen, blocked=0""",
            (user_id, bot_id, name[:60], now, now))

    async def mark_blocked(self, user_id: int, bot_id: int) -> None:
        await self._db.execute("UPDATE users SET blocked=1 WHERE user_id=? AND bot_id=?", (user_id, bot_id))
