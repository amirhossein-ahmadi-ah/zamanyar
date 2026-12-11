"""Group routers: command words (admins only) and the panel callbacks."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from peyk import F, Router, SkipHandler
from peyk.filters import StateFilter
from peyk.fsm import FSMContext, State, StatesGroup

from zamanyar.core import clock
from zamanyar.core.buttons import InlineKeyboard
from zamanyar.core.texts import t
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.common import is_group
from zamanyar.features.group_panel import triggers
from zamanyar.features.group_panel.panel import (
    INPUT_TIMEOUT, GpCb, preset_template, valid_template)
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

    async def bot_is_admin(chat_id: int, *, fresh: bool = True) -> bool:
        """Nothing but «راهنما» works until THIS bot is an admin of the group (it cannot do anything useful before)."""
        return await guard.is_admin(ctx.bot, chat_id, ctx.bot_id, fresh=fresh)

    async def reply(message: Any, key: str, **kw: object) -> None:
        try:
            await message.reply(t(key, **kw))
        except Exception as exc:
            logger.info("reply %s failed: %s", key, exc)

    async def _show(chat_id: int, data: dict, page: str, group: GroupRow | None, note: str, *, kb_text: tuple | None = None) -> bool:
        """Edit the panel message that asked for the input (``False`` when this input did not come from a panel)."""
        mid = data.get("panel_mid")
        if not mid:
            return False
        if kb_text is not None:
            text, kb = kb_text
        elif group is not None:
            text, kb = panel.page(page, group)
        else:
            return False
        try:
            await ctx.bot.edit_message_text(chat_id, int(mid), panel.with_note(note, text), reply_markup=kb)
        except Exception as exc:
            if "not modified" not in str(exc).lower():
                logger.info("panel edit after input failed: %s", exc)
        return True

    async def _tidy(message: Any) -> None:
        """The typed text is removed so the panel stays the only message."""
        try:
            await message.delete()
        except Exception:
            logger.debug("could not delete the input message", exc_info=True)

    # -- the text typed after «✏️ متن دلخواه» / «قالب نام» / «نام پایه» ----------------------------------------------------
    @router.message(StateFilter(BioInput.waiting), F.text)
    async def on_template_input(message: Any, state: FSMContext) -> None:
        if not is_group(message):
            raise SkipHandler
        data = await state.get_data()
        chat_id = int(message.chat_id)
        text = (message.text or "").strip()
        kind = str(data.get("kind") or "bio")
        back = "main" if kind == "bio" else "name"

        async def done(note_key: str, page: str, **kw: object) -> None:
            """Back to a page of the panel with a one-line result (or a plain reply when there is no panel)."""
            group = await app.groups.get(chat_id)
            if not await _show(chat_id, data, page, group, t(note_key, **kw)):
                await reply(message, note_key, **kw)

        async def again(error_key: str, **kw: object) -> None:
            """Stay in the question, with the problem shown inside the panel message."""
            if not await _show(chat_id, data, back, None, t(error_key, **kw), kb_text=panel.prompt(kind)):
                await reply(message, error_key, **kw)

        if time.monotonic() - float(data.get("started") or 0) > INPUT_TIMEOUT:
            await state.clear()
            await _tidy(message)
            await done("gp_input_timeout", back)
            return
        if triggers.normalize(text.lstrip("/")) in triggers.CANCEL:
            await state.clear()
            await _tidy(message)
            await done("gp_input_cancelled", back)
            return
        if text.startswith("/"):                       # some other command: drop the pending input, let it run
            await state.clear()
            raise SkipHandler
        if not await guard.is_admin(ctx.bot, chat_id, message.sender_id, fresh=True):
            await state.clear()
            return
        await _tidy(message)
        if kind == "title" and not clock.title_template_ok(text):
            await again("gp_err_title_tpl")
            return
        if kind == "base" and not 0 < len(text) <= 60:
            await again("gp_err_too_long", limit=60)
            return
        if kind == "bio":
            problem = valid_template(text)
            if problem:
                await again(problem, limit=clock.MAX_TEMPLATE_LEN)      # keep waiting: they can retry
                return
        await state.clear()
        group = await group_of(chat_id)
        if group is None:
            return
        if kind == "title":
            await panel.apply_title_template(ctx, chat_id, text)
            await done("gp_saved_title", "name", preview=clock.render_title(text, group.base_title or group.title or "", group.time_style))
        elif kind == "base":
            await panel.apply_base_title(ctx, chat_id, text)
            await done("gp_saved_base", "name")
        else:
            await panel.apply_template(ctx, chat_id, text)
            await done("gp_saved", "main", preview=clock.render(text, group.time_style))

    # -- command words ------------------------------------------------------------------------------------------------
    @router.message(F.text)
    async def on_text(message: Any, state: FSMContext | None = None) -> None:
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
        if not await bot_is_admin(chat_id):
            await reply(message, "gp_bot_not_admin")
            return

        if word in triggers.PANEL:
            sent = await message.answer(panel.main_text(group), reply_markup=panel.main_keyboard(group))
            mid = getattr(sent, "message_id", None)
            if mid and message.sender_id:
                await app.groups.open_panel(chat_id, int(mid), int(message.sender_id))     # only they may press its buttons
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
            if not rest:                                   # «تنظیم بیو» alone: ask for the text
                if state is None:
                    await reply(message, "gp_setbio_usage")
                    return
                await state.set_state(BioInput.waiting)
                await state.update_data(started=time.monotonic(), kind="bio", panel_mid=None)
                await reply(message, "gp_setbio_ask", limit=clock.MAX_TEMPLATE_LEN, vars=t("gp_vars_short"))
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
        if not await bot_is_admin(chat_id, fresh=page in _WRITES):
            await _answer(cb, t("gp_bot_not_admin_toast"), alert=True)
            return
        opener = await app.groups.panel_opener(chat_id, int(msg.message_id))
        if opener is not None and opener != cb.from_user_id and cb.from_user_id not in app.settings.owner_ids:
            await _answer(cb, t("gp_not_opener"), alert=True)
            return
        if page == "close":
            if state is not None:
                await state.clear()
            await app.groups.close_panel(chat_id, int(msg.message_id))
            try:
                await msg.edit_text(panel.closed(), reply_markup=None)
            except Exception as exc:
                logger.info("panel close: edit failed (%s)", exc)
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
                await state.update_data(started=time.monotonic(), kind=kind, panel_mid=int(msg.message_id))
            prompt, kb = panel.prompt(kind)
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
