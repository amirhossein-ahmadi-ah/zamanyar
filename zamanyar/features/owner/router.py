from __future__ import annotations

from typing import TYPE_CHECKING, Any

from peyk import Router, SkipHandler
from peyk.filters import ChatTypeFilter, StateFilter
from peyk.fsm import FSMContext

from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import is_private
from zamanyar.features.owner import pages  # noqa: F401  (importing registers the pages)
from zamanyar.features.owner.core import HOME, OwnerCb, OwnerInput


def create_owner_router(app: "App", ctx: BotCtx) -> Router:  # noqa: F821
    router = Router(name=f"owner:{ctx.bot_id}")
    panel = app.owner_panel

    @router.message(ChatTypeFilter("private"), lambda m: (getattr(m, "text", "") or "").strip().lower().split("@")[0] == "/owner")
    async def open_owner(message: Any, state: FSMContext | None = None) -> None:
        if not is_private(message) or not panel.is_owner(message.sender_id):
            raise SkipHandler
        if state is not None:
            await state.clear()
        _, view, markup = await panel.render(int(message.sender_id), HOME)
        await ctx.bot.send_message(message.chat_id, view.text, reply_markup=markup)

    @router.callback_query(OwnerCb.filter())
    async def on_callback(callback: Any, callback_data: OwnerCb, state: FSMContext | None = None) -> None:
        await panel.handle_callback(callback, callback_data, state, ctx.bot)

    @router.message(StateFilter(OwnerInput.waiting), ChatTypeFilter("private"))
    async def on_input(message: Any, state: FSMContext) -> None:
        if not await panel.handle_input(message, state, ctx.bot):
            raise SkipHandler

    return router
