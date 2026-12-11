"""What happens when a bot is added to / removed from a group."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from zamanyar.core.buttons import InlineButton, InlineKeyboard
from zamanyar.core.texts import label, t
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import bot_link, send

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)
_ALERT_COOLDOWN = 3600.0


class RegistrationService:
    def __init__(self, app: "App") -> None:
        self._app = app

    async def bot_added(self, ctx: BotCtx, chat_id: int, title: str, actor_id: int | None) -> None:
        app = self._app
        existing = await app.groups.get(chat_id)

        # The group already has a live bot of ours: this second one steps aside.
        if existing and not existing.left and existing.bot_id != ctx.bot_id:
            other = app.pool.get(existing.bot_id)
            if other is not None:
                await send(ctx.bot, chat_id, "already_served", username=other.username,
                           markup=InlineKeyboard(((InlineButton(text=label("btn_open_bot", username=other.username),
                                                                url=bot_link(other.username)),),)))
                await self._leave(ctx, chat_id)
                return

        if existing and not existing.left and existing.bot_id == ctx.bot_id:
            await app.groups.set_title(chat_id, title)
            return

        needed = existing.units if existing else 1
        usage = await app.capacity.usage(ctx.bot_id)
        if usage is not None and usage.free < needed:
            await self._turn_away(ctx, chat_id, title, needed)
            return

        group = await app.groups.register(chat_id, ctx.bot_id, title)
        logger.info("group %s (%s) registered on @%s", chat_id, title, ctx.username)
        key = "bot_added_free" if app.store.free_mode or group.paid else "bot_added_paid"
        await send(ctx.bot, chat_id, key, price=f"{app.store.price_toman:,}")
        await app.ticker.refresh_group(ctx, group.chat_id)

    async def _turn_away(self, ctx: BotCtx, chat_id: int, title: str, needed: int = 1) -> None:
        app = self._app
        free = await app.capacity.find_free_bot(exclude=ctx.bot_id, needed=needed)
        if free is not None:
            username = free.bot.username
            await send(ctx.bot, chat_id, "capacity_full", username=username, markup=InlineKeyboard(
                ((InlineButton(text=label("btn_open_bot", username=username), url=bot_link(username)),),)))
        else:
            await send(ctx.bot, chat_id, "capacity_full_none")
            await app.alert_owners("owner_alert_fleet_full", title=title, cooldown=_ALERT_COOLDOWN)
        logger.info("group %s turned away from @%s (full)", chat_id, ctx.username)
        await self._leave(ctx, chat_id)

    async def _leave(self, ctx: BotCtx, chat_id: int) -> None:
        try:
            await ctx.bot.leave_chat(chat_id)
        except Exception as exc:
            logger.warning("leave_chat %s failed: %s", chat_id, exc)

    async def bot_removed(self, ctx: BotCtx, chat_id: int) -> None:
        group = await self._app.groups.get(chat_id)
        if group is not None and group.bot_id == ctx.bot_id:
            await self._app.groups.mark_left(chat_id)
            logger.info("bot @%s left group %s", ctx.username, chat_id)
