"""Inline buttons whose colour is decided ONLY by their label (one file controls the whole look).

* primary (light green) — navigation and pages:    «بازگشت» «خانه» «قالب‌ها» «راهنما» «آمار» …
* danger  (red)         — stop actions:             «بستن» «لغو» «حذف …» «غیرفعال کردن …»
* success (green)       — confirm actions:          «تایید» «ذخیره» «فعال کردن …» «بله»
* no colour             — everything else.

``BUTTON_COLORS=0`` switches colours off. A caller's explicit ``style=`` is ignored on purpose.
"""

from __future__ import annotations

import os
import re

from peyk.keyboard import ButtonStyle, InlineKeyboard
from peyk.keyboard import InlineButton as _Base

_LEAD = re.compile(r"^[^\w]+")
_END = r"(?![\w‌])"
_STATE_START = ("✅", "❌", "⛔", "🚫", "▫️", "⬜", "☑️", "🟢", "🔴")
_NEUTRAL_START = ("⬅️", "◀️", "▶️", "🔙", "🏠", "⏮", "⏭")
_NAV = re.compile(r"^(?:بازگشت|برگشت|خانه|منوی اصلی|پنل اصلی)" + _END)
_DANGER = re.compile(
    r"^(?:غیرفعال کردن|غیر‌فعال کردن|خاموش کردن|لغو|انصراف|خیر|حذف|بستن|بازنشانی|پیش‌فرض|توقف|خروج)" + _END)
_SUCCESS = re.compile(
    r"^(?:فعال کردن|روشن کردن|تایید|تأیید|ذخیره|بله|شروع ارسال|پرداخت|بروزرسانی|حمایت مالی|افزودن|فعال‌سازی دستی|رایگان کردن|پولی کردن)"
    + _END)
_PAGE = re.compile(
    r"^(?:پرداخت و قیمت|متن دلخواه|قالب‌ها|قالب نام|نام گروه|نام پایه|فرمت ساعت|پیش‌نمایش|راهنما|وضعیت|آمار|درآمد|"
    r"بات‌ها|گروه‌ها|همگانی|سازندگان|کد منبع|تغییر|ظرفیت|توکن|عکس|دکمهٔ لینک|هر دو|فقط|ساده|کامل|مینیمال|رسمی)" + _END)

__all__ = ["InlineButton", "InlineKeyboard", "style_for", "rows"]


def _enabled() -> bool:
    return os.getenv("BUTTON_COLORS", "1").strip().lower() not in ("0", "false", "off", "no")


def style_for(label: str | None) -> str | None:
    text = (label or "").strip()
    if not text or text.startswith(_STATE_START):
        return None
    core = _LEAD.sub("", text)
    if not core:
        return None
    if _NAV.match(core):
        return "primary"
    if text.startswith(_NEUTRAL_START):
        return None
    if _PAGE.match(core):
        return "primary"
    if _DANGER.match(core):
        return "danger"
    if _SUCCESS.match(core):
        return "success"
    return None


class InlineButton(_Base):
    def __post_init__(self) -> None:
        super().__post_init__()
        auto = style_for(self.text) if _enabled() else None
        object.__setattr__(self, "style", ButtonStyle(auto) if auto else None)


def rows(buttons: list[InlineButton], per_row: int = 2) -> list[tuple[InlineButton, ...]]:
    """Lay buttons out in ``per_row`` columns."""
    return [tuple(buttons[i:i + per_row]) for i in range(0, len(buttons), per_row)]
