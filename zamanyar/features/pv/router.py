"""Private chat: ``/start`` panel, help, public stats, creators, source link, donation."""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING, Any

from peyk import CallbackData, F, Router, SkipHandler
from peyk.filters import CommandStart, StateFilter
from peyk.fsm import FSMContext, State, StatesGroup

from zamanyar.core.buttons import InlineButton, InlineKeyboard, rows
from zamanyar.core.texts import label, raw, t
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import bot_link, is_private, user_name
from zamanyar.features.owner.core import pack as owner_pack
from zamanyar.features.payments.service import MAX_DONATION_TOMAN, MIN_DONATION_TOMAN

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)
_FA_TO_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩,،", "01234567890123456789  ")
DONATE_TIMEOUT = 120.0


class PvCb(CallbackData, prefix="pv"):
    p: str


class DonateInput(StatesGroup):
    waiting = State()


def parse_amount(text: str) -> int | None:
    digits = re.sub(r"\D", "", (text or "").translate(_FA_TO_EN))
    return int(digits) if digits else None


def create_pv_router(app: "App", ctx: BotCtx) -> Router:
    router = Router(name=f"pv:{ctx.bot_id}")

    def cb(page: str) -> str:
        return PvCb(p=page).pack()

    async def home_text() -> str:
        usage = await app.capacity.usage(ctx.bot_id)
        if usage is not None and usage.full:
            free = await app.capacity.find_free_bot(exclude=ctx.bot_id)
            note = t("pv_full_other", username=free.bot.username) if free else t("pv_full_none")
        else:
            note = t("pv_capacity_ok", free=usage.free if usage else 0)
        return t("pv_home", note=note,
                 mode=t("pv_mode_free") if app.store.free_mode else t("pv_mode_paid", price=f"{app.store.price_toman:,}"))

    async def home_keyboard(user_id: int | None) -> InlineKeyboard:
        s = app.settings
        buttons = [
            InlineButton(text=label("pv_btn_help"), callback_data=cb("help")),
            InlineButton(text=label("pv_btn_stats"), callback_data=cb("stats")),
            InlineButton(text=label("pv_btn_donate"), callback_data=cb("donate")),
            InlineButton(text=label("pv_btn_creators"), callback_data=cb("creators")),
        ]
        if s.support_url:
            buttons.append(InlineButton(text=label("pv_btn_support"), url=s.support_url))
        if s.channel_url:
            buttons.append(InlineButton(text=label("pv_btn_channel"), url=s.channel_url))
        if s.source_url:
            buttons.append(InlineButton(text=label("pv_btn_source"), url=s.source_url))
        out = rows(buttons, 2)
        usage = await app.capacity.usage(ctx.bot_id)
        if usage is not None and usage.full:
            free = await app.capacity.find_free_bot(exclude=ctx.bot_id)
            if free:
                out.append((InlineButton(text=label("btn_open_bot", username=free.bot.username), url=bot_link(free.bot.username)),))
        if app.guard.is_owner(user_id):
            out.append((InlineButton(text=label("pv_btn_owner"), callback_data=owner_pack("home")),))
        return InlineKeyboard(tuple(out))

    async def edit(callback: Any, text: str, kb: InlineKeyboard) -> None:
        try:
            await callback.message.edit_text(text, reply_markup=kb)
        except Exception as exc:
            if "not modified" not in str(exc).lower():
                logger.info("pv edit failed (%s); sending fresh", exc)
                await ctx.bot.send_message(callback.chat_id, text, reply_markup=kb)

    back = InlineKeyboard(((InlineButton(text=label("btn_back"), callback_data=cb("home")),),))

    @router.message(CommandStart())
    async def on_start(message: Any, state: FSMContext | None = None) -> None:
        if not is_private(message):
            raise SkipHandler
        if state is not None:
            await state.clear()
        await app.users.touch(int(message.sender_id), ctx.bot_id, user_name(message.from_user))
        await message.answer(await home_text(), reply_markup=await home_keyboard(message.sender_id))

    @router.message(StateFilter(DonateInput.waiting), F.text)
    async def on_donate_amount(message: Any, state: FSMContext) -> None:
        if not is_private(message):
            raise SkipHandler
        data = await state.get_data()
        text = (message.text or "").strip()
        if text.startswith("/"):
            await state.clear()
            raise SkipHandler
        if time.monotonic() - float(data.get("started") or 0) > DONATE_TIMEOUT:
            await state.clear()
            await message.answer(t("donate_timeout"))
            return
        amount = parse_amount(text)
        if amount is None or not MIN_DONATION_TOMAN <= amount <= MAX_DONATION_TOMAN:
            await message.answer(t("donate_bad_amount", min=f"{MIN_DONATION_TOMAN:,}", max=f"{MAX_DONATION_TOMAN:,}"))
            return
        await state.clear()
        await app.payments.request_donation(ctx, int(message.chat_id), int(message.sender_id), amount)

    @router.message(F.text)
    async def on_pv_text(message: Any) -> None:
        if not is_private(message):
            raise SkipHandler
        text = (message.text or "").strip()
        if text.startswith("/") and not text.lower().startswith("/start"):
            raise SkipHandler
        await app.users.touch(int(message.sender_id), ctx.bot_id, user_name(message.from_user))
        await message.answer(await home_text(), reply_markup=await home_keyboard(message.sender_id))

    @router.callback_query(PvCb.filter())
    async def on_pv_callback(callback: Any, callback_data: PvCb, state: FSMContext | None = None) -> None:
        if str(getattr(callback.message, "chat_type", "private")).split(".")[-1].lower() != "private":
            return
        page = callback_data.p
        uid = callback.from_user_id
        if page == "home":
            await edit(callback, await home_text(), await home_keyboard(uid))
        elif page == "help":
            await edit(callback, t("pv_help"), back)
        elif page == "creators":
            await edit(callback, t("pv_creators"), back)
        elif page == "stats":
            snap = await app.stats.snapshot()
            await edit(callback, t("pv_stats", users=f"{snap.users:,}", groups=f"{snap.groups_present:,}",
                                   active=f"{snap.groups_active:,}", version=app.version), back)
        elif page == "donate":
            if state is not None:
                await state.set_state(DonateInput.waiting)
                await state.update_data(started=time.monotonic())
            await edit(callback, t("donate_ask", min=f"{MIN_DONATION_TOMAN:,}"), back)
        try:
            await callback.answer()
        except Exception:
            logger.debug("pv: answer failed", exc_info=True)

    return router
