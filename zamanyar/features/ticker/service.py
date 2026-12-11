"""The minute ticker: refreshes the description of every active group of every bot.

* aligned to the start of each minute (Tehran clock);
* a static template is sent once, not every minute;
* a per-bot request rate limit (``UPDATES_PER_SECOND``) keeps Bale happy;
* a group that keeps failing is retried less and less often, and its admins get ONE gentle notice.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from datetime import timedelta
from typing import TYPE_CHECKING

from zamanyar.core import clock
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import send
from zamanyar.features.registry.repository import GroupRow

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)

NOTICE_AFTER_FAILURES = 3        # tell the group once that the bot probably needs admin rights
SLOW_AFTER_FAILURES = 10         # then retry only every SLOW_EVERY minutes
SLOW_EVERY = 15
RENAME_CHECK_EVERY = 10        # minutes between «did an admin rename the group?» checks (one extra call)
_GONE_HINTS = ("chat not found", "kicked", "not a member", "bot was blocked", "forbidden", "chat_not_found")


def is_gone(exc: BaseException) -> bool:
    """True when the error says the bot is no longer in the chat (so the group is archived)."""
    code = getattr(exc, "error_code", None)
    text = (str(getattr(exc, "description", "") or "") + " " + str(exc)).lower()
    return code == 403 or any(h in text for h in _GONE_HINTS)


class _Pacer:
    """At most ``rate`` calls per second, shared by the tasks of one bot."""

    def __init__(self, rate: int) -> None:
        self._gap = 1.0 / max(rate, 1)
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._next > now:
                await asyncio.sleep(self._next - now)
                now = self._next
            self._next = now + self._gap


class Ticker:
    def __init__(self, app: "App") -> None:
        self._app = app
        self._task: asyncio.Task | None = None
        self.last_cycle: tuple[float, int, int] | None = None   # (finished_at, ok, failed)

    # -- lifecycle ---------------------------------------------------------------------------------------------------
    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="ticker")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _loop(self) -> None:
        while True:
            now = clock.now_tehran()
            await asyncio.sleep(max(60.0 - now.second - now.microsecond / 1e6, 0.5))
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("ticker cycle failed")

    # -- one cycle ---------------------------------------------------------------------------------------------------
    async def run_once(self) -> tuple[int, int]:
        """Refresh every due group of every running bot; returns ``(ok, failed)``."""
        app = self._app
        minute = clock.now_tehran().minute
        ok = failed = 0
        results = await asyncio.gather(*(self._run_bot(ctx, minute) for ctx in app.pool.all()), return_exceptions=True)
        for r in results:
            if isinstance(r, tuple):
                ok += r[0]
                failed += r[1]
            elif isinstance(r, Exception):
                logger.error("ticker bot run failed: %r", r)
        await app.groups.bump_daily(ok, failed)
        self.last_cycle = (time.time(), ok, failed)
        return ok, failed

    async def _run_bot(self, ctx: BotCtx, minute: int) -> tuple[int, int]:
        app = self._app
        groups = await app.groups.due(ctx.bot_id, free_mode=app.store.free_mode)
        pacer = _Pacer(app.settings.updates_per_second)
        sem = asyncio.Semaphore(10)
        counts = [0, 0]

        async def one(g: GroupRow) -> None:
            if g.fail_count >= SLOW_AFTER_FAILURES and minute % SLOW_EVERY != 0:
                return
            async with sem:
                outcome = await self._update(ctx, g, pacer, minute=minute)
            if outcome is True:
                counts[0] += 1
            elif outcome is False:
                counts[1] += 1

        await asyncio.gather(*(one(g) for g in groups))
        return counts[0], counts[1]

    async def _update(self, ctx: BotCtx, g: GroupRow, pacer: _Pacer, *, force: bool = False, minute: int | None = None) -> bool | None:
        """Description (+ title when the name clock is on). ``True`` updated, ``False`` failed, ``None`` nothing to do."""
        results = []
        if g.clock_enabled:
            results.append(await self._update_description(ctx, g, pacer, force))
        if g.name_clock:
            results.append(await self._update_title(ctx, g, pacer, force, minute))
        if False in results:
            return False
        return True if True in results else None

    async def _update_description(self, ctx: BotCtx, g: GroupRow, pacer: _Pacer, force: bool) -> bool | None:
        app = self._app
        text = clock.render(g.template, g.time_style)
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
        if digest == g.last_hash and not force:
            return None
        await pacer.wait()
        try:
            await ctx.bot.set_chat_description(g.chat_id, text)
        except Exception as exc:
            return await self._failed(ctx, g, exc)
        await app.groups.record_ok(g.chat_id, digest)
        return True

    async def _update_title(self, ctx: BotCtx, g: GroupRow, pacer: _Pacer, force: bool, minute: int | None) -> bool | None:
        """The group NAME with the time. An admin's rename is noticed every few minutes and becomes the new base name."""
        app = self._app
        base = g.base_title
        if base is None or (minute is not None and minute % RENAME_CHECK_EVERY == 0):
            await pacer.wait()
            try:
                current = getattr(await ctx.bot.get_chat(g.chat_id), "title", None)
            except Exception as exc:
                if base is None:
                    return await self._failed(ctx, g, exc)
                current = None
            if current and base is not None and current != base and current not in self._own_titles(g, base):
                base = current                       # an admin renamed the group: that is the new base name
                await app.groups.set_base_title(g.chat_id, base)
            elif base is None and current:
                base = current
                await app.groups.set_base_title(g.chat_id, base)
        if not base:
            return None
        title = clock.render_title(g.title_template, base, g.time_style)
        if title == g.last_title and not force:
            return None
        await pacer.wait()
        try:
            await ctx.bot.set_chat_title(g.chat_id, title)
        except Exception as exc:
            return await self._failed(ctx, g, exc)
        await app.groups.record_title(g.chat_id, title)
        return True

    @staticmethod
    def _own_titles(g: GroupRow, base: str) -> set[str]:
        """Every title this bot could have written in the last quarter hour (so they are never mistaken for a rename)."""
        now = clock.now_tehran()
        titles = {g.last_title} if g.last_title else set()
        for k in range(0, 16):
            titles.add(clock.render_title(g.title_template, base, g.time_style, now - timedelta(minutes=k)))
        return titles

    async def _failed(self, ctx: BotCtx, g: GroupRow, exc: BaseException) -> bool:
        app = self._app
        if is_gone(exc):
            logger.info("group %s: bot is gone (%s); archiving", g.chat_id, exc)
            await app.groups.mark_left(g.chat_id)
            return False
        fails = await app.groups.record_failure(g.chat_id)
        logger.info("group %s: description update failed (%s), streak=%s", g.chat_id, exc, fails)
        if fails >= NOTICE_AFTER_FAILURES and not g.notified:
            await app.groups.mark_notified(g.chat_id)
            await send(ctx.bot, g.chat_id, "need_admin")
        return False

    # -- single group (panel buttons, new groups) ----------------------------------------------------------------------
    async def refresh_group(self, ctx: BotCtx, chat_id: int) -> bool:
        """Update one group right now (ignores the unchanged-text shortcut)."""
        g = await self._app.groups.get(chat_id)
        if g is None or g.left or not (g.clock_enabled or g.name_clock) or not (self._app.store.free_mode or g.paid):
            return False
        return bool(await self._update(ctx, g, _Pacer(self._app.settings.updates_per_second), force=True))
