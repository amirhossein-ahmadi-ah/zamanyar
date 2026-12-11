"""The fleet: the main bot plus any helper bots the owner added from the panel.

Every bot gets its own :class:`peyk.Dispatcher` (routers cannot be shared) and its own supervised polling task, so a
helper bot can be added or removed while the process runs.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from peyk import Bot, Dispatcher, Router

logger = logging.getLogger(__name__)

RouterFactory = Callable[["BotCtx"], list[Router]]


class InvalidBotToken(Exception):
    """The token was rejected by Bale (or Bale could not be reached)."""


@dataclass
class BotCtx:
    bot_id: int
    username: str
    title: str
    bot: Bot
    is_main: bool
    dispatcher: Dispatcher | None = field(default=None, repr=False)
    task: asyncio.Task | None = field(default=None, repr=False)


class BotPool:
    def __init__(self, *, router_factory: RouterFactory, base_url: str | None = None) -> None:
        self._factory = router_factory
        self._base_url = base_url
        self._bots: dict[int, BotCtx] = {}

    def make_bot(self, token: str) -> Bot:
        return Bot(token, platform="bale", base_url=self._base_url)

    # -- lookup ------------------------------------------------------------------------------------------------------
    def get(self, bot_id: int) -> BotCtx | None:
        return self._bots.get(bot_id)

    def all(self) -> list[BotCtx]:
        return list(self._bots.values())

    @property
    def main(self) -> BotCtx | None:
        return next((c for c in self._bots.values() if c.is_main), None)

    # -- lifecycle ---------------------------------------------------------------------------------------------------
    async def identify(self, token: str) -> tuple[Bot, int, str, str]:
        """Validate ``token`` with getMe; returns ``(bot, id, username, title)`` or raises :class:`InvalidBotToken`."""
        bot = self.make_bot(token)
        try:
            me = await bot.me()
        except Exception as exc:
            await _close(bot)
            raise InvalidBotToken(str(exc)) from exc
        return bot, int(me.id), me.username or "", me.first_name or ""

    async def start(self, bot: Bot, bot_id: int, username: str, title: str, *, is_main: bool) -> BotCtx:
        if bot_id in self._bots:
            await _close(bot)
            return self._bots[bot_id]
        ctx = BotCtx(bot_id, username, title, bot, is_main)
        dp = Dispatcher()
        for router in self._factory(ctx):
            dp.include_router(router)
        ctx.dispatcher = dp
        ctx.task = asyncio.create_task(self._supervise(ctx), name=f"poll:{username or bot_id}")
        self._bots[bot_id] = ctx
        logger.info("bot @%s started (%s)", username, "main" if is_main else "helper")
        return ctx

    async def _supervise(self, ctx: BotCtx) -> None:
        """Polling must never die silently: restart after any error, with a growing pause."""
        delay = 2.0
        while True:
            try:
                assert ctx.dispatcher is not None
                await ctx.dispatcher.start_polling(ctx.bot, handle_signals=False, close_bots=False)
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("polling of @%s crashed; restarting in %.0fs", ctx.username, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60.0)

    async def stop(self, bot_id: int) -> None:
        ctx = self._bots.pop(bot_id, None)
        if ctx is None:
            return
        if ctx.dispatcher is not None:
            try:
                await ctx.dispatcher.stop_polling()
            except Exception:
                logger.debug("stop_polling failed", exc_info=True)
        if ctx.task is not None:
            ctx.task.cancel()
            await asyncio.gather(ctx.task, return_exceptions=True)
        await _close(ctx.bot)
        logger.info("bot @%s stopped", ctx.username)

    async def stop_all(self) -> None:
        for bot_id in list(self._bots):
            await self.stop(bot_id)


async def _close(bot: Bot) -> None:
    try:
        await bot.close()
    except Exception:
        logger.debug("bot close failed", exc_info=True)
