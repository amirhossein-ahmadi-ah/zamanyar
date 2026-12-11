"""Group routers: command words (admins only) and the panel callbacks."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from peyk import F, Router, SkipHandler
from peyk.filters import StateFilter
from peyk.fsm import FSMContext, State, StatesGroup

from zamanyar.core import clock
from zamanyar.core.buttons import InlineButton, InlineKeyboard
from zamanyar.core.texts import label, t
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import is_group
from zamanyar.features.group_panel import triggers
from zamanyar.features.group_panel.panel import (
    INPUT_TIMEOUT, GpCb, pack, preset_template, valid_template)
from zamanyar.features.registry.repository import GroupRow

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)

#: pages that change something: the admin check is repeated live (no cache)
_WRITES = frozenset({"toggle", "togglename", "edit_title", "edit_base", "setstyle", "preset", "reset_yes", "now", "pay", "edit"})


class BioInput(StatesGroup):
    waiting = State()


def create_group_router(app: "App", ctx: BotCtx) -> Router:
    router = Router(name=f"group:{ctx.bot_id}")
    panel, guard = app.group_panel, app.guard

    async def group_of(chat_id: int, title: str = "") -> GroupRow | None:
        """The group row served by THIS bot (a group nobody registered yet is registered now, capacity permitting)."""
        row = await app.groups.get(chat_id)
        if row is None or row.left or (row.bot_id != ctx.bot_id and app.pool.get(row.bot_id) is None):
            await app.registration.bot_added(ctx, chat_id, title, None)
            row = await app.groups.get(chat_id)
        return row if row is not None and not row.left and row.bot_id == ctx.bot_id else None

    async def reply(message: Any, key: str, **kw: object) -> None:
        try:
            await message.reply(t(key, **kw))
        except Exception as exc:
            logger.info("reply %s failed: %s", key, exc)

    # -- the template typed after «✏️ متن دلخواه» ------------------------------------------------------------------------
    @router.message(StateFilter(BioInput.waiting), F.text)
    async def on_template_input(message: Any, state: FSMContext) -> None:
        if not is_group(message):
            raise SkipHandler
        data = await state.get_data()
        text = (message.text or "").strip()
        if time.monotonic() - float(data.get("started") or 0) > INPUT_TIMEOUT:
            await state.clear()
            await reply(message, "gp_input_timeout")
            return
        if triggers.normalize(text.lstrip("/")) in triggers.CANCEL:
            await state.clear()
            await reply(message, "gp_input_cancelled")
            return
        if text.startswith("/"):                       # some other command: drop the pending input, let it run
            await state.clear()
            raise SkipHandler
        if not await guard.is_admin(ctx.bot, int(message.chat_id), message.sender_id, fresh=True):
            await state.clear()
            return
        kind = str(data.get("kind") or "bio")
        if kind == "title" and not clock.title_template_ok(text):
            await reply(message, "gp_err_title_tpl")
            return
        if kind == "base" and not 0 < len(text) <= 60:
            await reply(message, "gp_err_too_long", limit=60)
            return
        if kind == "bio":
            problem = valid_template(text)
            if problem:
                await reply(message, problem, limit=clock.MAX_TEMPLATE_LEN)      # keep waiting: they can retry
                return
        await state.clear()
        group = await group_of(int(message.chat_id))
        if group is None:
            return
        if kind == "title":
            await panel.apply_title_template(ctx, group.chat_id, text)
            await reply(message, "gp_saved_title", preview=clock.render_title(text, group.base_title or group.title or "", group.time_style))
        elif kind == "base":
            await panel.apply_base_title(ctx, group.chat_id, text)
            await reply(message, "gp_saved_base")
        else:
            await panel.apply_template(ctx, group.chat_id, text)
            await reply(message, "gp_saved", preview=clock.render(text, group.time_style))

    # -- command words ------------------------------------------------------------------------------------------------
    @router.message(F.text)
    async def on_text(message: Any) -> None:
        if not is_group(message):
            raise SkipHandler
        parsed = triggers.parse(message.text, ctx.username)
        if parsed is None:
            raise SkipHandler
        word, rest = parsed
        public = word in triggers.HELP or word in triggers.ABOUT
        known = word in (triggers.PANEL | triggers.ENABLE | triggers.DISABLE | triggers.STATUS | triggers.REMOVEBIO
                         | triggers.SETBIO) or public
        if not known or (rest and word not in triggers.SETBIO):
            raise SkipHandler
        chat_id = int(message.chat_id)
        if public:
            if word in triggers.ABOUT:
                await reply(message, "about", source=app.settings.source_url or "", version=app.version)
            else:
                await message.reply(panel.help_text())
            return
        if not await guard.is_admin(ctx.bot, chat_id, message.sender_id, fresh=True):
            raise SkipHandler
        group = await group_of(chat_id, getattr(message.chat, "title", "") or "")
        if group is None:
            return

        if word in triggers.PANEL:
            await message.answer(panel.main_text(group), reply_markup=panel.main_keyboard(group))
        elif word in triggers.STATUS:
            await message.answer(panel.stats_text(group))
        elif word in triggers.ENABLE:
            if not (app.store.free_mode or group.paid):
                await app.payments.request_activation(ctx, group, message.sender_id)
            elif group.clock_enabled:
                await reply(message, "already_on")
            else:
                await app.groups.set_enabled(chat_id, True)
                await app.ticker.refresh_group(ctx, chat_id)
                await reply(message, "enabled_ok")
        elif word in triggers.DISABLE:
            if group.clock_enabled:
                await app.groups.set_enabled(chat_id, False)
                await reply(message, "disabled_ok")
            else:
                await reply(message, "already_off")
        elif word in triggers.REMOVEBIO:
            await panel.apply_template(ctx, chat_id, None)
            await reply(message, "gp_reset_done")
        elif word in triggers.SETBIO:
            if not rest:
                await reply(message, "gp_setbio_usage")
                return
            problem = valid_template(rest)
            if problem:
                await reply(message, problem, limit=clock.MAX_TEMPLATE_LEN)
                return
            await panel.apply_template(ctx, chat_id, rest)
            await reply(message, "gp_saved", preview=clock.render(rest, group.time_style))

    # -- panel buttons ------------------------------------------------------------------------------------------------
    @router.callback_query(GpCb.filter())
    async def on_callback(cb: Any, callback_data: GpCb, state: FSMContext | None = None) -> None:
        msg = getattr(cb, "message", None)
        if msg is None or not is_group(msg):
            await _answer(cb)
            return
        chat_id, page, arg = int(cb.chat_id), callback_data.p, callback_data.a
        group = await group_of(chat_id)
        if group is None:
            await _answer(cb, t("gp_not_registered"), alert=True)
            return
        if not await guard.is_admin(ctx.bot, chat_id, cb.from_user_id, fresh=page in _WRITES):
            await _answer(cb, t("gp_not_admin"), alert=True)
            return
        if page == "close":
            try:
                await msg.delete()
            except Exception:
                logger.debug("panel close: delete failed", exc_info=True)
            await _answer(cb)
            return

        toast: str | None = None
        shown_page: str | None = None
        if page == "toggle":
            toast = await panel.toggle(ctx, group)
        elif page == "setstyle":
            await panel.apply_style(ctx, chat_id, arg)
            toast = t("gp_toast_style")
        elif page == "preset":
            template = preset_template(arg)
            if template:
                await panel.apply_template(ctx, chat_id, template)
                toast = t("gp_toast_preset")
        elif page == "reset_yes":
            await panel.apply_template(ctx, chat_id, None)
            toast = t("gp_toast_reset")
        elif page == "now":
            ok = await app.ticker.refresh_group(ctx, chat_id)
            toast = t("gp_toast_now_ok") if ok else t("gp_toast_now_fail")
        elif page == "pay":
            await app.payments.request_activation(ctx, group, cb.from_user_id)
            await _answer(cb)
            return
        elif page == "togglename":
            toast = await panel.toggle_name(ctx, group)
            shown_page = "name"
        elif page in {"edit", "edit_title", "edit_base"}:
            kind = {"edit": "bio", "edit_title": "title", "edit_base": "base"}[page]
            if state is not None:
                await state.set_state(BioInput.waiting)
                await state.update_data(started=time.monotonic(), kind=kind)
            prompt = {"bio": t("gp_edit_prompt", limit=clock.MAX_TEMPLATE_LEN, vars=t("gp_vars_short")),
                      "title": t("gp_edit_title_prompt", vars=t("gp_vars_short")),
                      "base": t("gp_edit_base_prompt")}[kind]
            kb = InlineKeyboard(((InlineButton(text=label("btn_cancel"), callback_data=pack("name" if kind != "bio" else "main")),),))
            await _edit(msg, prompt, kb)
            await _answer(cb)
            return
        elif page in {"cancel", "name", "main"}:
            if state is not None:
                await state.clear()

        group = await app.groups.get(chat_id) or group
        shown = shown_page or (page if page in {"stats", "style", "presets", "help", "preview", "reset", "name"} else "main")
        text, kb = panel.page(shown, group, arg)
        await _edit(msg, text, kb)
        await _answer(cb, toast)

    return router


async def _edit(message: Any, text: str, kb: InlineKeyboard) -> None:
    try:
        await message.edit_text(text, reply_markup=kb)
    except Exception as exc:
        if "not modified" not in str(exc).lower():
            logger.info("panel edit failed: %s", exc)


async def _answer(cb: Any, text: str | None = None, *, alert: bool = False) -> None:
    try:
        await cb.answer(text, show_alert=alert) if text else await cb.answer()
    except Exception:
        logger.debug("callback answer failed", exc_info=True)
