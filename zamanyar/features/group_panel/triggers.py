"""Group command words: short, forgiving, with or without a slash (Persian and English)."""

from __future__ import annotations

_FIX = str.maketrans({"ي": "ی", "ك": "ک", "‌": "", "ـ": ""})


def normalize(word: str) -> str:
    return word.translate(_FIX).strip().lower()


def _words(*items: str) -> frozenset[str]:
    return frozenset(normalize(i) for i in items)


PANEL = _words("panel", "settings", "پنل", "تنظیمات")
ENABLE = _words("enable", "فعال", "فعال‌سازی")
DISABLE = _words("disable", "غیرفعال", "غیرفعال‌سازی")
STATUS = _words("status", "وضعیت")
HELP = _words("help", "start", "راهنما")
ABOUT = _words("about", "source", "درباره", "سورس")
SETBIO = _words("setbio", "تنظیم بیو")
REMOVEBIO = _words("removebio", "حذف بیو", "بیو پیش‌فرض")
CANCEL = _words("cancel", "لغو", "انصراف")


def parse(text: str | None, bot_username: str) -> tuple[str, str] | None:
    """``(word, rest)`` for a message that addresses this bot, else ``None``.

    ``/panel@this_bot`` works, ``/panel@another_bot`` is ignored (it belongs to the other bot)."""
    if not text:
        return None
    body = text.strip()
    if not body:
        return None
    if body.startswith("/"):
        body = body[1:]
    head, _, rest = body.partition(" ")
    head, rest = head.strip(), rest.strip()
    if "@" in head:
        head, _, target = head.partition("@")
        if target.lower() != bot_username.lower():
            return None
    word = normalize(head)
    if not word:
        return None
    # two-word commands ("حذف بیو")
    if rest:
        first, _, after = rest.partition(" ")
        two = normalize(f"{head} {first}")
        if two in REMOVEBIO:
            return two, ""
        if two in SETBIO:
            return two, after.strip()
    return word, rest
