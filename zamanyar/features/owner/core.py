"""Owner panel framework: stateless ``own:`` callbacks, edit-in-place pages, one-message text input.

* every callback and every text input re-checks that the sender is an owner;
* a page is ``async (panel, uid, arg, n) -> View`` registered with ``@page("name")``;
* unknown / stale pages re-render home; all of it works only in private chat.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from peyk import CallbackData
from peyk.fsm import State, StatesGroup

from zamanyar.core.buttons import InlineButton, InlineKeyboard
from zamanyar.core.texts import label, t

if TYPE_CHECKING:
    from zamanyar.app import App

logger = logging.getLogger(__name__)

HOME = "home"
PAGE_SIZE = 8
INPUT_TIMEOUT = 180.0
MAX_CB_BYTES = 64


class OwnerCb(CallbackData, prefix="own"):
    page: str
    arg: str = ""
    n: int = 0


class OwnerInput(StatesGroup):
    waiting = State()


@dataclass(frozen=True)
class Btn:
    label: str
    page: str = ""
    arg: str = ""
    n: int = 0
    url: str | None = None


@dataclass
class View:
    text: str = ""
    grid: list[Btn] = field(default_factory=list)            # two columns
    rows: list[list[Btn]] = field(default_factory=list)      # explicit rows
    back: str | None = None
    back_arg: str = ""
    alert: str | None = None                                 # answered on the callback; no edit when text is empty
    expect: tuple[str, str] | None = None                    # (kind, arg): wait for one text message


PageFn = Callable[["OwnerPanel", int, str, int], Awaitable[View]]
InputFn = Callable[["OwnerPanel", int, str, str], Awaitable[View]]
PAGES: dict[str, PageFn] = {}
INPUTS: dict[str, InputFn] = {}
SECRET_INPUTS: set[str] = set()      # the owner's message is deleted after reading (tokens)


def page(name: str) -> Callable[[PageFn], PageFn]:
    def deco(fn: PageFn) -> PageFn:
        PAGES[name] = fn
        return fn
    return deco


def on_input(kind: str, *, secret: bool = False) -> Callable[[InputFn], InputFn]:
    def deco(fn: InputFn) -> InputFn:
        INPUTS[kind] = fn
        if secret:
            SECRET_INPUTS.add(kind)
        return fn
    return deco


def pack(page_name: str, arg: str = "", n: int = 0) -> str | None:
    data = OwnerCb(page=page_name, arg=arg, n=n).pack()
    return data if len(data.encode("utf-8")) <= MAX_CB_BYTES else None


def slice_page(items: list, n: int, size: int = PAGE_SIZE) -> tuple[list, int, int]:
    total = max((len(items) + size - 1) // size, 1)
    n = min(max(n, 0), total - 1)
    return items[n * size:(n + 1) * size], n, total


def pager(page_name: str, arg: str, n: int, total: int) -> list[Btn]:
    row: list[Btn] = []
    if n > 0:
        row.append(Btn("⬅️", page_name, arg, n - 1))
    row.append(Btn(f"🔄 {n + 1}/{max(total, 1)}", page_name, arg, n))
    if n + 1 < total:
        row.append(Btn("➡️", page_name, arg, n + 1))
    return row


def confirm_rows(yes_page: str, arg: str, back_page: str, back_arg: str = "") -> list[list[Btn]]:
    return [[Btn(label("btn_yes"), yes_page, arg, 1), Btn(label("btn_no"), back_page, back_arg)]]


class OwnerPanel:
    def __init__(self, app: "App") -> None:
        self.app = app
        self.drafts: dict[int, dict[str, Any]] = {}      # broadcast composer drafts (memory only, one per owner)

    def is_owner(self, uid: object) -> bool:
        return self.app.guard.is_owner(uid)

    # -- rendering ---------------------------------------------------------------------------------------------------
    def keyboard(self, view: View, page_name: str) -> InlineKeyboard | None:
        def mk(b: Btn) -> InlineButton | None:
            if b.url:
                return InlineButton(text=b.label, url=b.url)
            data = pack(b.page, b.arg, b.n)
            if data is None:
                logger.warning("owner panel: callback too long, button dropped (%s/%s)", b.page, b.arg)
                return None
            return InlineButton(text=b.label, callback_data=data)

        out: list[tuple[InlineButton, ...]] = []
        buttons = [x for x in (mk(b) for b in view.grid) if x is not None]
        out.extend(tuple(buttons[i:i + 2]) for i in range(0, len(buttons), 2))
        for row in view.rows:
            built = tuple(x for x in (mk(b) for b in row) if x is not None)
            if built:
                out.append(built)
        if page_name != HOME:
            nav = []
            if view.back:
                nav.append(Btn(label("btn_back"), view.back, view.back_arg))
            nav.append(Btn(label("btn_home"), HOME))
            out.append(tuple(x for x in (mk(b) for b in nav) if x is not None))
        return InlineKeyboard(tuple(out)) if out else None

    async def render(self, uid: int, page_name: str, arg: str = "", n: int = 0) -> tuple[str, View, InlineKeyboard | None]:
        fn = PAGES.get(page_name)
        if fn is None:
            page_name, fn, arg, n = HOME, PAGES[HOME], "", 0
        view = await fn(self, uid, arg, n)
        return page_name, view, self.keyboard(view, page_name)

    # -- callbacks ---------------------------------------------------------------------------------------------------
    async def handle_callback(self, callback: Any, cb: OwnerCb, state: Any | None, ctx_bot: Any) -> None:
        uid = getattr(callback, "from_user_id", None)
        if not self.is_owner(uid):
            return
        chat_id = getattr(callback, "chat_id", None)
        msg = getattr(callback, "message", None)
        if msg is None or str(getattr(msg, "chat_type", "private")).split(".")[-1].lower() != "private":
            return
        try:
            if state is not None:
                await state.clear()                       # navigating away drops a pending input
            if cb.page == "cancel":
                cb = OwnerCb(page=cb.arg or HOME)
            name, view, markup = await self.render(uid, cb.page, cb.arg, cb.n)
            if view.text:
                await self._edit(msg, ctx_bot, chat_id, view.text, markup)
            await self._answer(callback, view.alert)
            if view.expect is not None and state is not None:
                await state.set_state(OwnerInput.waiting)
                await state.update_data(kind=view.expect[0], arg=view.expect[1], started=time.monotonic(),
                                        chat_id=chat_id, message_id=getattr(msg, "message_id", None), back=name)
        except Exception:
            logger.exception("owner panel: callback %s failed", cb.page)
            await self._answer(callback)

    @staticmethod
    async def _answer(callback: Any, text: str | None = None) -> None:
        try:
            await callback.answer(text, show_alert=True) if text else await callback.answer()
        except Exception:
            logger.debug("owner panel: answer failed", exc_info=True)

    @staticmethod
    async def _edit(msg: Any, bot: Any, chat_id: Any, text: str, markup: Any) -> None:
        try:
            await msg.edit_text(text, reply_markup=markup)
        except Exception as exc:
            if "not modified" in str(exc).lower():
                return
            logger.info("owner panel: edit failed (%s); sending a fresh message", exc)
            await bot.send_message(chat_id, text, reply_markup=markup)

    # -- text input --------------------------------------------------------------------------------------------------
    async def handle_input(self, message: Any, state: Any, bot: Any) -> bool:
        """One owner message while waiting for input. ``False`` = not input (caller lets other handlers run)."""
        uid = getattr(message, "sender_id", None)
        if not self.is_owner(uid):
            return False
        data = await state.get_data()
        text = (getattr(message, "text", None) or "").strip()
        if text.startswith("/") or not text:
            await state.clear()
            return False
        kind = str(data.get("kind"))
        await state.clear()
        if time.monotonic() - float(data.get("started") or 0) > INPUT_TIMEOUT:
            await bot.send_message(message.chat_id, t("own_input_timeout"))
            return True
        if kind in SECRET_INPUTS:
            try:
                await bot.delete_message(message.chat_id, message.message_id)
            except Exception:
                logger.info("owner panel: could not delete the secret message")
        fn = INPUTS.get(kind)
        if fn is None:
            return True
        try:
            view = await fn(self, int(uid), str(data.get("arg") or ""), text)
        except Exception:
            logger.exception("owner panel: input %s failed", kind)
            return True
        back = str(data.get("back") or HOME)
        keyboard = self.keyboard(view, back if back != HOME else "x")
        if view.expect is not None:
            await state.set_state(OwnerInput.waiting)
            await state.update_data(kind=view.expect[0], arg=view.expect[1], started=time.monotonic(),
                                    chat_id=data.get("chat_id"), message_id=data.get("message_id"), back=back)
        chat_id, message_id = data.get("chat_id"), data.get("message_id")
        try:
            if message_id is not None:
                await bot.edit_message_text(chat_id, message_id, view.text, reply_markup=keyboard)
                return True
        except Exception as exc:
            logger.info("owner panel: could not edit the panel after input (%s)", exc)
        await bot.send_message(chat_id or message.chat_id, view.text, reply_markup=keyboard)
        return True


def cancel_row(back_page: str) -> list[Btn]:
    return [Btn(label("btn_cancel"), "cancel", back_page)]
