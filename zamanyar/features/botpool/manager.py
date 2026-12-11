"""Adding / removing helper bots at run time (owner panel)."""

from __future__ import annotations

import logging
from enum import Enum
from typing import TYPE_CHECKING

from zamanyar.features.botpool.pool import InvalidBotToken

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)


class AddResult(str, Enum):
    OK = "ok"
    INVALID = "invalid"
    DUPLICATE = "duplicate"


class FleetManager:
    def __init__(self, app: "App") -> None:
        self._app = app

    async def add_helper(self, token: str) -> tuple[AddResult, str]:
        """Validate the token with getMe, store it, start polling. Returns ``(result, @username)``."""
        app = self._app
        token = token.strip()
        try:
            bot, bot_id, username, title = await app.pool.identify(token)
        except InvalidBotToken:
            return AddResult.INVALID, ""
        if await app.bots.get(bot_id) is not None or app.pool.get(bot_id) is not None:
            await bot.close()
            return AddResult.DUPLICATE, username
        await app.bots.upsert(bot_id, username=username, title=title, token=token, is_main=False,
                              capacity=app.store.default_capacity)
        await app.pool.start(bot, bot_id, username, title, is_main=False)
        logger.info("helper bot @%s added", username)
        return AddResult.OK, username

    async def remove_helper(self, bot_id: int) -> int:
        """Stop and forget a helper bot; its groups are archived. Returns how many groups lost their bot."""
        app = self._app
        row = await app.bots.get(bot_id)
        if row is None or row.is_main:
            return 0
        affected = await app.bots.used(bot_id)
        await app.pool.stop(bot_id)
        await app.db.execute("UPDATE groups SET left_at = datetime('now') WHERE bot_id = ? AND left_at IS NULL", (bot_id,))
        await app.bots.delete(bot_id)
        logger.info("helper bot %s removed (%d groups archived)", row.username, affected)
        return affected

    async def start_saved_helpers(self) -> None:
        """At start-up: bring every stored helper bot back; a dead token is reported, not fatal."""
        app = self._app
        for row in await app.bots.extras():
            try:
                bot, bot_id, username, title = await app.pool.identify(row.token)
            except InvalidBotToken:
                logger.error("helper bot @%s: its token no longer works; skipped", row.username)
                continue
            await app.pool.start(bot, bot_id, username, title, is_main=False)
