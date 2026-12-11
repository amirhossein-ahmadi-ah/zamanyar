"""The group panel: one inline message, edited in place, that manages everything about the clock."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from peyk import CallbackData

from zamanyar.core import clock
from zamanyar.core.buttons import InlineButton, InlineKeyboard, rows
from zamanyar.core.style import finalize, page_link
from zamanyar.core.texts import label, raw, t
from zamanyar.features.botpool.pool import BotCtx
from zamanyar.features.registry.repository import GroupRow

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)

PRESETS = ("simple", "full", "minimal", "formal")
INPUT_TIMEOUT = 120.0


class GpCb(CallbackData, prefix="gp"):
    p: str
    a: str = ""


def pack(page: str, arg: str = "") -> str:
    return GpCb(p=page, a=arg).pack()


def _btn(text: str, page: str, arg: str = "") -> InlineButton:
    return InlineButton(text=text, callback_data=pack(page, arg))


class GroupPanel:
    def __init__(self, app: "App") -> None:
        self._app = app

    # -- text ----------------------------------------------------------------------------------------------------------
    def _mode_line(self, g: GroupRow) -> str:
        if self._app.store.free_mode:
            return t("gp_mode_free")
        return t("gp_mode_paid_ok") if g.paid else t("gp_mode_paid_locked", price=f"{self._app.store.price_toman:,}")

    def _state_word(self, g: GroupRow) -> str:
        return t("gp_state_on") if g.clock_enabled else t("gp_state_off")

    def _style_word(self, style: str) -> str:
        return t(f"gp_style_{style}")

    def main_text(self, g: GroupRow) -> str:
        return t("gp_main", state=self._state_word(g), mode=self._mode_line(g), style=self._style_word(g.time_style),
                 template=t("gp_template_custom") if g.template else t("gp_template_default"),
                 name=t("gp_state_on") if g.name_clock else t("gp_state_off"))

    def stats_text(self, g: GroupRow) -> str:
        return t("gp_stats", state=self._state_word(g), mode=self._mode_line(g), ok=f"{g.updates_ok:,}",
                 failed=f"{g.updates_failed:,}", last=clock.format_dt(g.last_update_at),
                 since=clock.format_dt(g.registered_at))

    @staticmethod
    def help_text() -> str:
        return t("gp_help", more=page_link(raw("gp_help_more_title"), raw("gp_help_more")))

    def name_text(self, g: GroupRow) -> str:
        example = clock.render_title(g.title_template, g.base_title or g.title or t("gp_name_sample"), g.time_style)
        return t("gp_name_page", example=example, state=t("gp_state_on") if g.name_clock else t("gp_state_off"),
                 base=g.base_title or "—", template=g.title_template or t("default_title_template"))

    def name_keyboard(self, g: GroupRow) -> InlineKeyboard:
        toggle = _btn(label("gp_btn_name_off") if g.name_clock else label("gp_btn_name_on"), "togglename")
        return InlineKeyboard(((toggle,), (_btn(label("gp_btn_name_tpl"), "edit_title"), _btn(label("gp_btn_name_base"), "edit_base")),
                               (_btn(label("btn_back"), "main"),)))

    # -- keyboards -----------------------------------------------------------------------------------------------------
    def main_keyboard(self, g: GroupRow) -> InlineKeyboard:
        app = self._app
        out: list[tuple[InlineButton, ...]] = []
        if not app.store.free_mode and not g.paid:
            out.append((_btn(label("gp_btn_pay", price=f"{app.store.price_toman:,}"), "pay"),))
        toggle = _btn(label("gp_btn_disable"), "toggle") if g.clock_enabled else _btn(label("gp_btn_enable"), "toggle")
        grid = [
            toggle, _btn(label("gp_btn_name"), "name"),
            _btn(label("gp_btn_edit"), "edit"), _btn(label("gp_btn_presets"), "presets"),
            _btn(label("gp_btn_style"), "style"), _btn(label("gp_btn_preview"), "preview"),
            _btn(label("gp_btn_now"), "now"), _btn(label("gp_btn_stats"), "stats"),
        ]
        out.extend(rows(grid))
        out.append((_btn(label("gp_btn_help"), "help"), _btn(label("gp_btn_close"), "close")))
        return InlineKeyboard(tuple(out))

    @staticmethod
    def back_keyboard() -> InlineKeyboard:
        return InlineKeyboard(((_btn(label("btn_back"), "main"),),))

    def style_keyboard(self, g: GroupRow) -> InlineKeyboard:
        buttons = [_btn(("✅ " if g.time_style == s else "") + label(f"gp_style_btn_{s}"), "setstyle", s)
                   for s in clock.STYLES]
        return InlineKeyboard((*rows(buttons, 1), (_btn(label("btn_back"), "main"),)))

    def presets_keyboard(self) -> InlineKeyboard:
        buttons = [_btn(label(f"preset_{p}_name"), "preset", p) for p in PRESETS]
        return InlineKeyboard((*rows(buttons, 2), (_btn(label("gp_btn_reset"), "reset"), _btn(label("btn_back"), "main"))))

    # -- pages (text, keyboard) ----------------------------------------------------------------------------------------
    @staticmethod
    def with_note(note: str | None, text: str) -> str:
        """A one-line result («✅ ذخیره شد») above a page, for edits that follow typed input."""
        return finalize(f"{note}\n\n{text}") if note else text

    @staticmethod
    def prompt(kind: str) -> tuple[str, InlineKeyboard]:
        """The question shown while the panel waits for typed input, with a cancel button back to the right page."""
        text = {"bio": t("gp_edit_prompt", limit=clock.MAX_TEMPLATE_LEN, vars=t("gp_vars_short")),
                "title": t("gp_edit_title_prompt", vars=t("gp_vars_short")),
                "base": t("gp_edit_base_prompt")}[kind]
        back = "main" if kind == "bio" else "name"
        return text, InlineKeyboard(((_btn(label("btn_cancel"), back),),))

    @staticmethod
    def closed() -> str:
        return t("gp_closed")

    def page(self, name: str, g: GroupRow, arg: str = "") -> tuple[str, InlineKeyboard]:
        if name == "stats":
            return self.stats_text(g), self.back_keyboard()
        if name == "name":
            return self.name_text(g), self.name_keyboard(g)
        if name == "style":
            return t("gp_style_page", current=self._style_word(g.time_style)), self.style_keyboard(g)
        if name == "presets":
            return t("gp_presets_page", vars=raw("gp_vars_short")), self.presets_keyboard()
        if name == "help":
            return self.help_text(), self.back_keyboard()
        if name == "preview":
            return t("gp_preview", text=clock.render(g.template, g.time_style)), self.back_keyboard()
        if name == "reset":
            kb = InlineKeyboard(((_btn(label("btn_yes"), "reset_yes"), _btn(label("btn_no"), "presets")),))
            return t("gp_reset_confirm"), kb
        return self.main_text(g), self.main_keyboard(g)

    # -- actions -------------------------------------------------------------------------------------------------------
    async def toggle(self, ctx: BotCtx, g: GroupRow) -> str:
        """Flip the clock; returns the toast text."""
        app = self._app
        if g.clock_enabled:
            await app.groups.set_enabled(g.chat_id, False)
            return t("gp_toast_off")
        if not (app.store.free_mode or g.paid):
            return t("gp_toast_need_pay")
        await app.groups.set_enabled(g.chat_id, True)
        await app.ticker.refresh_group(ctx, g.chat_id)
        return t("gp_toast_on")

    async def toggle_name(self, ctx: BotCtx, g: GroupRow) -> str:
        """Turn the name clock on/off; returns the toast. It costs a second capacity unit, so a full bot refuses."""
        app = self._app
        if g.name_clock:
            await app.groups.set_name_clock(g.chat_id, False)
            if g.base_title:
                try:
                    await ctx.bot.set_chat_title(g.chat_id, g.base_title)       # give the group its own name back
                except Exception as exc:
                    logger.info("restoring the title of %s failed: %s", g.chat_id, exc)
            return t("gp_toast_name_off")
        if not (app.store.free_mode or g.paid):
            return t("gp_toast_need_pay")
        usage = await app.capacity.usage(ctx.bot_id)
        if usage is not None and usage.free < 1:
            return t("gp_toast_name_full")
        base = g.base_title
        if not base:
            try:
                base = getattr(await ctx.bot.get_chat(g.chat_id), "title", None)
            except Exception as exc:
                logger.info("get_chat %s failed: %s", g.chat_id, exc)
                return t("gp_toast_name_fail")
        if not base:
            return t("gp_toast_name_fail")
        await app.groups.set_name_clock(g.chat_id, True, base)
        await app.ticker.refresh_group(ctx, g.chat_id)
        return t("gp_toast_name_on")

    async def apply_title_template(self, ctx: BotCtx, chat_id: int, template: str | None) -> None:
        await self._app.groups.set_title_template(chat_id, template)
        await self._app.ticker.refresh_group(ctx, chat_id)

    async def apply_base_title(self, ctx: BotCtx, chat_id: int, base: str) -> None:
        await self._app.groups.set_base_title(chat_id, base)
        await self._app.ticker.refresh_group(ctx, chat_id)

    async def apply_template(self, ctx: BotCtx, chat_id: int, template: str | None) -> None:
        await self._app.groups.set_template(chat_id, template)
        await self._app.ticker.refresh_group(ctx, chat_id)

    async def apply_style(self, ctx: BotCtx, chat_id: int, style: str) -> None:
        if style in clock.STYLES:
            await self._app.groups.set_style(chat_id, style)
            await self._app.ticker.refresh_group(ctx, chat_id)


def valid_template(text: str) -> str | None:
    """``None`` when fine, otherwise the text key of the problem."""
    if not text.strip():
        return "gp_err_empty"
    if len(text) > clock.MAX_TEMPLATE_LEN:
        return "gp_err_too_long"
    return None


def preset_template(preset: str) -> str | None:
    return raw(f"preset_{preset}") if preset in PRESETS else None


__all__ = ["GpCb", "GroupPanel", "INPUT_TIMEOUT", "PRESETS", "pack", "preset_template", "valid_template"]
