"""Broadcast («همگانی»): one text (optionally with one link button) to users, groups, or both.

Each recipient is served by the bot that knows it. A rate limit keeps the sends polite, a blocked user is marked
and skipped next time, and the owner can stop a run at any moment. One run at a time.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from zamanyar.core.buttons import InlineButton, InlineKeyboard
from zamanyar.core.clock import utc_iso
from zamanyar.core.style import finalize

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)

TARGETS = ("users", "groups", "all")
PER_SECOND = 8


@dataclass
class Run:
    id: int
    target: str
    text: str
    button: tuple[str, str] | None
    total: int = 0
    ok: int = 0
    failed: int = 0
    done: bool = False
    cancelled: bool = False
    task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def sent(self) -> int:
        return self.ok + self.failed


class BroadcastService:
    def __init__(self, app: "App") -> None:
        self._app = app
        self.current: Run | None = None

    @property
    def running(self) -> bool:
        return self.current is not None and not self.current.done

    async def _recipients(self, target: str) -> list[tuple[int, int, str]]:
        """``(bot_id, chat_id, kind)`` — the user and group ids a bot can reach."""
        db = self._app.db
        out: list[tuple[int, int, str]] = []
        if target in ("users", "all"):
            for r in await db.fetchall("SELECT bot_id, user_id FROM users WHERE blocked = 0"):
                out.append((r["bot_id"], r["user_id"], "user"))
        if target in ("groups", "all"):
            for r in await db.fetchall("SELECT bot_id, chat_id FROM groups WHERE left_at IS NULL"):
                out.append((r["bot_id"], r["chat_id"], "group"))
        return out

    async def count(self, target: str) -> int:
        return len(await self._recipients(target))

    async def start(self, target: str, text: str, button: tuple[str, str] | None = None) -> Run:
        if self.running:
            raise RuntimeError("a broadcast is already running")
        recipients = await self._recipients(target)
        db = self._app.db
        await db.execute("INSERT INTO broadcasts(created_at, target, total, preview) VALUES(?,?,?,?)",
                         (utc_iso(), target, len(recipients), text[:80]))
        row_id = await db.scalar("SELECT MAX(id) FROM broadcasts")
        run = Run(row_id, target, text, button, total=len(recipients))
        self.current = run
        run.task = asyncio.create_task(self._run(run, recipients), name=f"broadcast:{row_id}")
        return run

    def cancel(self) -> None:
        if self.current is not None and not self.current.done:
            self.current.cancelled = True

    async def stop(self) -> None:
        self.cancel()
        if self.current is not None and self.current.task is not None:
            await asyncio.gather(self.current.task, return_exceptions=True)

    async def _run(self, run: Run, recipients: list[tuple[int, int, str]]) -> None:
        app = self._app
        gap = 1.0 / PER_SECOND
        markup = None
        if run.button:
            markup = InlineKeyboard(((InlineButton(text=run.button[0], url=run.button[1]),),))
        body = finalize(run.text)
        try:
            for bot_id, chat_id, kind in recipients:
                if run.cancelled:
                    break
                ctx = app.pool.get(bot_id)
                if ctx is None:
                    run.failed += 1
                    continue
                try:
                    await ctx.bot.send_message(chat_id, body, reply_markup=markup)
                    run.ok += 1
                except Exception as exc:
                    run.failed += 1
                    if kind == "user":
                        await app.users.mark_blocked(chat_id, bot_id)
                    logger.debug("broadcast to %s failed: %s", chat_id, exc)
                await asyncio.sleep(gap)
        finally:
            run.done = True
            await app.db.execute("UPDATE broadcasts SET ok=?, failed=?, finished=1 WHERE id=?", (run.ok, run.failed, run.id))
