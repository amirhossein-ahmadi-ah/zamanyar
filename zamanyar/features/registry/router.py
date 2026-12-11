"""Join / leave events of the bot itself."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from peyk import F, Router, SkipHandler

from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import is_private

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)


def create_registry_router(app: "App", ctx: BotCtx) -> Router:
    router = Router(name=f"registry:{ctx.bot_id}")

    @router.message(F.new_chat_members)
    async def on_new_members(message) -> None:
        if is_private(message) or ctx.bot_id not in (message.new_chat_members or []):
            raise SkipHandler
        title = getattr(message.chat, "title", "") or ""
        await app.registration.bot_added(ctx, int(message.chat_id), title, message.sender_id)

    @router.message(F.left_chat_member)
    async def on_left_member(message) -> None:
        if message.left_chat_member == ctx.bot_id:
            await app.registration.bot_removed(ctx, int(message.chat_id))
            return
        raise SkipHandler

    return router
