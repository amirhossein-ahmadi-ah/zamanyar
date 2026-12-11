"""Small helpers shared by the feature routers."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from typing import Any

from peyk.keyboard import InlineKeyboard

from zamanyar.core.texts import t

logger = logging.getLogger(__name__)


def is_private(message: Any) -> bool:
    return str(getattr(message, "chat_type", "") or getattr(getattr(message, "chat", None), "type", "")).split(".")[-1].lower() == "private"


def is_group(message: Any) -> bool:
    kind = str(getattr(message, "chat_type", "") or getattr(getattr(message, "chat", None), "type", "")).split(".")[-1].lower()
    return kind in {"group", "supergroup"}


def user_name(user: Any) -> str:
    if user is None:
        return ""
    first = getattr(user, "first_name", "") or ""
    last = getattr(user, "last_name", "") or ""
    return (f"{first} {last}".strip() or getattr(user, "username", "") or "")


def bot_link(username: str) -> str:
    return f"https://ble.ir/{username.lstrip('@')}"


async def send(bot: Any, chat_id: int, key: str, *, markup: InlineKeyboard | None = None, **kw: object) -> Any:
    """Send a text of ``texts.json``; failures are logged, never raised."""
    try:
        return await bot.send_message(chat_id, t(key, **kw), reply_markup=markup)
    except Exception as exc:
        logger.info("send %s to %s failed: %s", key, chat_id, exc)
        return None


class AdminGuard:
    """«Is this user allowed to manage the group?» — group admins and bot owners.

    Navigation may use a short cache; every write passes ``fresh=True`` so a demoted admin is refused at once."""

    def __init__(self, owner_ids: tuple[int, ...], *, ttl: float = 60.0, max_entries: int = 2000) -> None:
        self._owners = frozenset(owner_ids)
        self._ttl = ttl
        self._max = max_entries
        self._cache: OrderedDict[tuple[int, int], tuple[float, bool]] = OrderedDict()

    def is_owner(self, user_id: object) -> bool:
        return isinstance(user_id, int) and user_id in self._owners

    async def is_admin(self, bot: Any, chat_id: int, user_id: int | None, *, fresh: bool = False) -> bool:
        if not isinstance(user_id, int):
            return False
        if user_id in self._owners:
            return True
        key = (chat_id, user_id)
        hit = self._cache.get(key)
        now = time.monotonic()
        if hit is not None and hit[0] > now and not fresh:
            return hit[1]
        try:
            admins = await bot.get_chat_administrators(chat_id)
            value = any(getattr(getattr(a, "user", None), "id", None) == user_id for a in admins)
        except Exception as exc:
            logger.info("admin check failed for chat %s: %s", chat_id, exc)
            value = False
        self._cache[key] = (now + self._ttl, value)
        self._cache.move_to_end(key)
        while len(self._cache) > self._max:
            self._cache.popitem(last=False)
        return value

    def forget(self, chat_id: int, user_id: int) -> None:
        self._cache.pop((chat_id, user_id), None)


def link_button_rows(*pairs: tuple[str, str | None]) -> InlineKeyboard | None:
    from zamanyar.core.buttons import InlineButton
    buttons = tuple(InlineButton(text=label, url=url) for label, url in pairs if url)
    return InlineKeyboard((buttons,)) if buttons else None


__all__ = ["AdminGuard", "bot_link", "is_group", "is_private", "link_button_rows", "send", "user_name", "t"]
